import * as THREE from "three";
import { SplatMesh } from "@sparkjsdev/spark";
import type { AtlasFrameAsset, AtlasManifest, AtlasSplatAsset } from "./types";

const BYTES_PER_SPLAT = 20;

const manifestCache = new Map<string, Promise<AtlasManifest>>();
const binaryCache = new Map<string, Promise<ArrayBuffer>>();

export function loadAtlasManifest(
  manifestUrl: string,
  forceRefresh = false
): Promise<AtlasManifest> {
  if (!forceRefresh) {
    const existing = manifestCache.get(manifestUrl);
    if (existing) return existing;
  }

  const sep = manifestUrl.includes("?") ? "&" : "?";
  const url = forceRefresh ? `${manifestUrl}${sep}t=${Date.now()}` : manifestUrl;

  const promise = fetch(url, { cache: "no-store" }).then(async (res) => {
    if (!res.ok) {
      throw new Error(`Failed to fetch Atlas manifest (${res.status}): ${manifestUrl}`);
    }
    return (await res.json()) as AtlasManifest;
  });

  manifestCache.set(manifestUrl, promise);
  return promise;
}

function fetchBinaryCached(
  url: string,
  onProgress?: (loaded: number, total: number) => void
): Promise<ArrayBuffer> {
  const existing = binaryCache.get(url);
  if (existing) {
    existing.then((buf) => onProgress?.(buf.byteLength, buf.byteLength)).catch(() => {});
    return existing;
  }

  const promise = (async () => {
    const res = await fetch(url);
    if (!res.ok) {
      throw new Error(`Failed to fetch spatial asset (${res.status}): ${url}`);
    }

    const total = Number(res.headers.get("content-length") ?? 0);
    if (!res.body || !total) {
      const buf = await res.arrayBuffer();
      onProgress?.(buf.byteLength, buf.byteLength);
      return buf;
    }

    const reader = res.body.getReader();
    const chunks: Uint8Array[] = [];
    let loaded = 0;

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      if (value) {
        chunks.push(value);
        loaded += value.byteLength;
        onProgress?.(loaded, total);
      }
    }

    const merged = new Uint8Array(loaded);
    let offset = 0;
    for (const chunk of chunks) {
      merged.set(chunk, offset);
      offset += chunk.byteLength;
    }
    return merged.buffer;
  })();

  binaryCache.set(url, promise);
  return promise;
}

export async function createNativeSplatMesh(
  asset: AtlasSplatAsset,
  onProgress?: (loaded: number, total: number) => void
): Promise<SplatMesh> {
  const mesh = new SplatMesh({
    url: asset.url,
    onProgress: (event) => {
      if (event.lengthComputable) {
        onProgress?.(event.loaded, event.total);
      }
    },
  });
  await mesh.initialized;
  return mesh;
}

export async function createRgbdSplatMesh(
  frame: AtlasFrameAsset,
  onProgress?: (loaded: number, total: number) => void
): Promise<SplatMesh> {
  const buffer = await fetchBinaryCached(frame.splatBinUrl, onProgress);

  const strideBytes = frame.bytesPerPoint || BYTES_PER_SPLAT;
  if (buffer.byteLength % strideBytes !== 0) {
    throw new Error(
      `Invalid RGB-D binary length (${buffer.byteLength}) for ${frame.splatBinUrl}`
    );
  }

  const count = buffer.byteLength / strideBytes;
  const view = new DataView(buffer);

  const orientation = new THREE.Quaternion(...frame.camera.quaternion);
  const position = new THREE.Vector3();
  const scales = new THREE.Vector3();
  const color = new THREE.Color();

  const mesh = new SplatMesh({
    maxSplats: count,
    constructSplats: (splats) => {
      for (let i = 0; i < count; i++) {
        const off = i * strideBytes;

        position.set(
          view.getFloat32(off, true),
          view.getFloat32(off + 4, true),
          view.getFloat32(off + 8, true)
        );

        const radius = view.getFloat32(off + 12, true);
        scales.set(radius, radius, radius * 0.48);

        color.setRGB(
          view.getUint8(off + 16) / 255,
          view.getUint8(off + 17) / 255,
          view.getUint8(off + 18) / 255
        );

        const alpha = view.getUint8(off + 19) / 255;

        splats.pushSplat(position, scales, orientation, alpha, color);
      }
    },
  });

  await mesh.initialized;
  return mesh;
}
