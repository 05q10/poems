import { NextResponse } from "next/server";
import { DEFAULT_POEM_SLUG, getPoemBySlug } from "@/content/registry";

interface IncomingMessage {
  role: "user" | "assistant";
  content: string;
}

interface ChatRequestBody {
  poemSlug?: unknown;
  stanza?: unknown;
  messages?: unknown;
}

const DEFAULT_GEMINI_MODEL = "gemini-2.5-flash";
const MAX_HISTORY_TURNS = 12;

export async function POST(request: Request) {
  const apiKey = process.env.GEMINI_API_KEY?.trim();
  if (!apiKey) {
    return NextResponse.json(
      {
        error:
          "Gemini API key is not configured yet. Add GEMINI_API_KEY to .env.local (or your deployment environment) to enable Ask the Poem.",
        code: "MISSING_API_KEY",
      },
      { status: 503 }
    );
  }

  let body: ChatRequestBody;
  try {
    body = (await request.json()) as ChatRequestBody;
  } catch {
    return NextResponse.json(
      { error: "Invalid JSON request body." },
      { status: 400 }
    );
  }

  const requestedSlug =
    typeof body.poemSlug === "string" ? body.poemSlug : DEFAULT_POEM_SLUG;
  const activePoem = getPoemBySlug(requestedSlug);
  const maxStanza = activePoem.stanzas.length;

  const stanzaNum =
    typeof body.stanza === "number" &&
    Number.isInteger(body.stanza) &&
    body.stanza >= 1 &&
    body.stanza <= maxStanza
      ? body.stanza
      : 1;

  if (!Array.isArray(body.messages) || body.messages.length === 0) {
    return NextResponse.json(
      { error: "At least one message is required." },
      { status: 400 }
    );
  }

  const sanitizedMessages: IncomingMessage[] = body.messages
    .filter(
      (m): m is IncomingMessage =>
        Boolean(m) &&
        typeof m === "object" &&
        (m.role === "user" || m.role === "assistant") &&
        typeof m.content === "string" &&
        m.content.trim().length > 0
    )
    .slice(-MAX_HISTORY_TURNS)
    .map((m) => ({
      role: m.role,
      content: m.content.trim().slice(0, 2000),
    }));

  if (
    sanitizedMessages.length === 0 ||
    sanitizedMessages[sanitizedMessages.length - 1]?.role !== "user"
  ) {
    return NextResponse.json(
      { error: "The latest message must be a non-empty user question." },
      { status: 400 }
    );
  }

  const rawModel = process.env.GEMINI_MODEL?.trim() || "";
  const cleanedModel = rawModel
    .replace(/^GEMINI_MODEL\s*=\s*/i, "")
    .replace(/^["']|["']$/g, "")
    .replace(/^models\//i, "")
    .trim();
  let activeModel = cleanedModel || DEFAULT_GEMINI_MODEL;

  const contents = sanitizedMessages.map((msg) => ({
    role: msg.role === "assistant" ? "model" : "user",
    parts: [{ text: msg.content }],
  }));

  const requestBody = JSON.stringify({
    system_instruction: {
      parts: [{ text: activePoem.buildTutorSystemInstruction(stanzaNum) }],
    },
    contents,
    generationConfig: {
      temperature: 0.4,
      maxOutputTokens: 2048,
    },
  });

  const invokeGemini = (targetModel: string) =>
    fetch(
      `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(
        targetModel
      )}:generateContent`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "x-goog-api-key": apiKey,
        },
        body: requestBody,
      }
    );

  const parseErrorMessage = async (res: Response): Promise<string> => {
    const raw = await res.text().catch(() => "");
    try {
      const parsed = JSON.parse(raw) as { error?: { message?: string } };
      return parsed.error?.message?.trim() || raw;
    } catch {
      return raw;
    }
  };

  const discoverCompatibleModels = async (
    excluded: Set<string>
  ): Promise<string[]> => {
    try {
      const listRes = await fetch(
        "https://generativelanguage.googleapis.com/v1beta/models",
        {
          headers: { "x-goog-api-key": apiKey },
        }
      );
      if (!listRes.ok) return [];
      const listData = (await listRes.json()) as {
        models?: Array<{ name?: string; supportedGenerationMethods?: string[] }>;
      };
      const candidates = (listData.models ?? [])
        .filter(
          (m) =>
            m.name &&
            Array.isArray(m.supportedGenerationMethods) &&
            m.supportedGenerationMethods.includes("generateContent")
        )
        .map((m) => m.name!.replace(/^models\//i, ""))
        .filter(
          (id) =>
            id.startsWith("gemini-") &&
            !excluded.has(id) &&
            !/-(image|tts|audio|live|embedding|computer-use|robotics|exp)\b/i.test(id)
        );

      const preferredOrder = [
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
        "gemini-3.5-flash-lite",
        "gemini-3.6-flash",
        "gemini-4-hydrogen",
        "gemini-2.0-flash",
        "gemini-2.0-flash-lite",
        "gemini-4-neon",
      ];

      const ordered: string[] = [];
      for (const pref of preferredOrder) {
        if (candidates.includes(pref)) {
          ordered.push(pref);
        }
      }
      for (const id of candidates) {
        if (!ordered.includes(id)) {
          ordered.push(id);
        }
      }
      return ordered;
    } catch {
      return [];
    }
  };

  try {
    const triedModels = new Set<string>([activeModel]);
    let geminiResponse = await invokeGemini(activeModel);

    // Retry on compatible Flash/Lite models if configured model is unsupported (400/404) or quota-exhausted (429)
    if (
      geminiResponse.status === 400 ||
      geminiResponse.status === 404 ||
      geminiResponse.status === 429
    ) {
      const initialErrDetail = await parseErrorMessage(geminiResponse);
      const isKeyError = /api key/i.test(initialErrDetail);
      if (isKeyError) {
        return NextResponse.json(
          {
            error: `Gemini API key error: ${initialErrDetail || "Please verify GEMINI_API_KEY in .env.local."}`,
          },
          { status: 502 }
        );
      }

      const fallbacks = await discoverCompatibleModels(triedModels);
      for (const candidate of fallbacks.slice(0, 3)) {
        triedModels.add(candidate);
        activeModel = candidate;
        geminiResponse = await invokeGemini(candidate);
        if (geminiResponse.ok) {
          break;
        }
        if (
          geminiResponse.status !== 400 &&
          geminiResponse.status !== 404 &&
          geminiResponse.status !== 429
        ) {
          break;
        }
      }

      if (!geminiResponse.ok && geminiResponse.status === 429) {
        const finalRateDetail = await parseErrorMessage(geminiResponse);
        console.error("Gemini API 429 across models:", [...triedModels], finalRateDetail);
        return NextResponse.json(
          {
            error: `Gemini rate/quota limit (429) on ${activeModel}: ${finalRateDetail || "Please wait a moment or check quota in Google AI Studio."}`,
          },
          { status: 429 }
        );
      }

      if (
        !geminiResponse.ok &&
        (geminiResponse.status === 400 || geminiResponse.status === 404)
      ) {
        const finalErr = await parseErrorMessage(geminiResponse);
        return NextResponse.json(
          {
            error: `Gemini API returned ${geminiResponse.status} (${activeModel}): ${finalErr || initialErrDetail}`,
          },
          { status: 502 }
        );
      }
    }

    if (!geminiResponse.ok) {
      if (geminiResponse.status === 429) {
        const rateDetail = await parseErrorMessage(geminiResponse);
        return NextResponse.json(
          {
            error: `Gemini rate/quota limit (429) on ${activeModel}: ${rateDetail || "Please wait a moment and try again."}`,
          },
          { status: 429 }
        );
      }
      if (geminiResponse.status === 401 || geminiResponse.status === 403) {
        return NextResponse.json(
          {
            error:
              "Gemini rejected the configured API key. Please check GEMINI_API_KEY in .env.local.",
          },
          { status: 502 }
        );
      }

      const errorDetail = await parseErrorMessage(geminiResponse);
      console.error("Gemini API error:", geminiResponse.status, errorDetail);
      return NextResponse.json(
        {
          error: `Gemini API returned status ${geminiResponse.status} (${activeModel})${errorDetail ? `: ${errorDetail}` : "."}`,
        },
        { status: 502 }
      );
    }

    const payload = (await geminiResponse.json()) as {
      candidates?: Array<{
        content?: {
          parts?: Array<{ text?: string; thought?: boolean }>;
        };
      }>;
    };

    const reply =
      payload.candidates?.[0]?.content?.parts
        ?.filter((p) => !p.thought)
        .map((p) => p.text ?? "")
        .join("")
        .trim() || "";

    if (!reply) {
      return NextResponse.json(
        {
          error:
            "Gemini returned an empty response. Try rephrasing your question.",
        },
        { status: 502 }
      );
    }

    return NextResponse.json({ reply, model: activeModel });
  } catch (err) {
    console.error("Failed to reach Gemini API:", err);
    return NextResponse.json(
      {
        error:
          "Could not reach the Gemini API. Please check your network connection and try again.",
      },
      { status: 502 }
    );
  }
}
