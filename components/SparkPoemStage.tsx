"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { Canvas, extend, useFrame, useThree } from "@react-three/fiber";
import { OrbitControls } from "@react-three/drei";
import { SparkRenderer, SplatMesh } from "@sparkjsdev/spark";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import {
  box3ToAtlasBounds,
  clampPointToBounds,
  computeBalancedCameraPose,
  computeEffectiveFovY,
  type CameraViewPose,
} from "@/lib/atlas/camera";
import {
  createNativeSplatMesh,
  createRgbdSplatMesh,
} from "@/lib/atlas/loader";
import type { AtlasBounds, AtlasManifest } from "@/lib/atlas/types";

const Spark = extend(SparkRenderer);

export interface SparkPoemStageProps {
  poemSlug?: string;
  manifest: AtlasManifest;
  activeFrameIndex: number;
  totalStanzas: number;
  resetSignal?: number;
  onZoomTransition?: (direction: "next" | "prev") => void;
  onZoomApproachProgress?: (progress: number) => void;
  onLoadProgress?: (progress: number) => void;
  onReady?: (measuredBounds: AtlasBounds | null) => void;
  onError?: (message: string) => void;
}

interface LoadedMeshEntry {
  id: string;
  mesh: SplatMesh;
  measuredBounds: AtlasBounds | null;
}

interface CameraTransitionState {
  active: boolean;
  mode: "co-registered" | "independent";
  elapsed: number;
  duration: number;
  fromPos: THREE.Vector3;
  toPos: THREE.Vector3;
  fromTarget: THREE.Vector3;
  toTarget: THREE.Vector3;
  fromFov: number;
  toFov: number;
}

interface PortalOverlayState {
  active: boolean;
  elapsed: number;
  duration: number;
  settleDuration: number;
  direction: 1 | -1;
}

const ZOOM_TRIGGER_COOLDOWN_MS = 2600;

/**
 * Subtle 3D drifting winter snowflakes scaled to the foreground view.
 */
function WinterSnowMotes({
  center,
  warm = false,
}: {
  center: [number, number, number];
  warm?: boolean;
}) {
  const pointsRef = useRef<THREE.Points>(null);

  const { geometry, material } = useMemo(() => {
    const count = 220;
    const positions = new Float32Array(count * 3);
    let seed = 4129;
    const rand = () => {
      seed = (seed * 16807) % 2147483647;
      return (seed - 1) / 2147483646;
    };

    for (let i = 0; i < count; i++) {
      positions[i * 3] = (rand() - 0.5) * 34;
      positions[i * 3 + 1] = (rand() - 0.3) * 16;
      positions[i * 3 + 2] = (rand() - 0.5) * 34;
    }

    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(positions, 3));

    const canvas = document.createElement("canvas");
    canvas.width = 32;
    canvas.height = 32;
    const ctx = canvas.getContext("2d");
    if (ctx) {
      const grad = ctx.createRadialGradient(16, 16, 0, 16, 16, 16);
      if (warm) {
        grad.addColorStop(0, "rgba(255, 224, 158, 0.88)");
        grad.addColorStop(0.5, "rgba(232, 178, 96, 0.38)");
        grad.addColorStop(1, "rgba(232, 178, 96, 0)");
      } else {
        grad.addColorStop(0, "rgba(236, 244, 255, 0.92)");
        grad.addColorStop(0.5, "rgba(198, 218, 240, 0.4)");
        grad.addColorStop(1, "rgba(198, 218, 240, 0)");
      }
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, 32, 32);
    }
    const texture = new THREE.CanvasTexture(canvas);

    const mat = new THREE.PointsMaterial({
      size: warm ? 0.12 : 0.13,
      map: texture,
      transparent: true,
      opacity: warm ? 0.42 : 0.52,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    });

    return { geometry: geo, material: mat };
  }, [warm]);

  useFrame((state) => {
    const pts = pointsRef.current;
    if (!pts) return;
    const t = state.clock.elapsedTime;
    pts.position.set(
      center[0] + Math.sin(t * 0.25) * 0.35,
      center[1] - ((t * 0.32) % 3.5) + 1.5,
      center[2] + Math.cos(t * 0.2) * 0.25
    );
  });

  return <points ref={pointsRef} geometry={geometry} material={material} />;
}

function SparkSceneGraph({
  poemSlug = "stopping-by-woods",
  manifest,
  activeFrameIndex,
  totalStanzas,
  resetSignal = 0,
  portalCanvasRef,
  onZoomTransition,
  onZoomApproachProgress,
  onLoadProgress,
  onReady,
  onError,
}: SparkPoemStageProps & {
  portalCanvasRef: React.RefObject<HTMLCanvasElement | null>;
}) {
  const gl = useThree((state) => state.gl);
  const size = useThree((state) => state.size);
  const getThree = useThree((state) => state.get);

  const controlsRef = useRef<OrbitControlsImpl>(null);
  const [meshes, setMeshes] = useState<LoadedMeshEntry[]>([]);
  const meshesRef = useRef<LoadedMeshEntry[]>([]);
  const blendWeightsRef = useRef<number[]>([]);
  const pressedKeysRef = useRef<Set<string>>(new Set());
  const userInteractingRef = useRef(false);
  const lastFrameIndexRef = useRef<number>(activeFrameIndex);
  const lastResetSignalRef = useRef<number>(resetSignal);
  const initialPoseAppliedRef = useRef(false);
  const zoomCooldownUntilRef = useRef<number>(0);
  const lastReportedApproachRef = useRef<number>(0);
  const pointerDownRef = useRef(false);
  const transitionLockUntilRef = useRef(0);

  const scratchForwardRef = useRef(new THREE.Vector3());
  const scratchRightRef = useRef(new THREE.Vector3());
  const scratchMoveRef = useRef(new THREE.Vector3());

  const portalStateRef = useRef<PortalOverlayState>({
    active: false,
    elapsed: 0,
    duration: 1.05,
    settleDuration: 0.16,
    direction: 1,
  });

  const transitionRef = useRef<CameraTransitionState>({
    active: false,
    mode: manifest.registrationMode ?? "independent",
    elapsed: 0,
    duration: 1.75,
    fromPos: new THREE.Vector3(),
    toPos: new THREE.Vector3(),
    fromTarget: new THREE.Vector3(),
    toTarget: new THREE.Vector3(),
    fromFov: 50,
    toFov: 50,
  });

  const sparkOptions = useMemo(
    () => ({
      renderer: gl,
      sortRadial: true,
      preBlurAmount: 0.22,
      focalAdjustment: 1.0,
      maxStdDev: Math.sqrt(8),
    }),
    [gl]
  );

  // Track pointer drags separately from scroll wheel inertia
  useEffect(() => {
    const dom = gl.domElement;
    const onPointerDown = () => {
      pointerDownRef.current = true;
      transitionRef.current.active = false;
    };
    const onPointerUp = () => {
      pointerDownRef.current = false;
    };
    dom.addEventListener("pointerdown", onPointerDown);
    window.addEventListener("pointerup", onPointerUp);
    return () => {
      dom.removeEventListener("pointerdown", onPointerDown);
      window.removeEventListener("pointerup", onPointerUp);
    };
  }, [gl]);

  // WASD / Q / E movement through the winter landscape
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.isContentEditable)
      ) {
        return;
      }
      pressedKeysRef.current.add(e.code);
      if (["KeyW", "KeyA", "KeyS", "KeyD", "KeyQ", "KeyE"].includes(e.code)) {
        transitionRef.current.active = false;
      }
    };
    const onKeyUp = (e: KeyboardEvent) => {
      pressedKeysRef.current.delete(e.code);
    };
    const onBlur = () => pressedKeysRef.current.clear();

    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    window.addEventListener("blur", onBlur);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
      window.removeEventListener("blur", onBlur);
    };
  }, []);

  const getPoseForFrame = useCallback(
    (frameIndex: number): CameraViewPose | null => {
      const frame = manifest.frames[frameIndex] ?? manifest.frames[0];
      if (!frame) return null;
      const measured = meshes[frameIndex]?.measuredBounds ?? null;
      return computeBalancedCameraPose(frame, measured, size.width, size.height);
    },
    [manifest.frames, meshes, size.height, size.width]
  );

  // Load all Spark assets once per manifest
  useEffect(() => {
    let cancelled = false;
    const created: SplatMesh[] = [];

    async function loadAll() {
      try {
        const progressMap = new Map<string, { loaded: number; total: number }>();
        const reportProgress = () => {
          let loaded = 0;
          let total = 0;
          for (const item of progressMap.values()) {
            loaded += item.loaded;
            total += item.total;
          }
          if (total > 0) {
            onLoadProgress?.(Math.min(1, loaded / total));
          }
        };

        let entries: LoadedMeshEntry[] = [];

        if (manifest.renderMode === "splat" && manifest.splats.length > 0) {
          entries = await Promise.all(
            manifest.splats.map(async (splat) => {
              const mesh = await createNativeSplatMesh(splat, (loaded, total) => {
                progressMap.set(splat.id, { loaded, total });
                reportProgress();
              });
              created.push(mesh);
              const box = mesh.getBoundingBox(true);
              const measuredBounds = box.isEmpty() ? null : box3ToAtlasBounds(box);
              return { id: splat.id, mesh, measuredBounds };
            })
          );
        } else {
          entries = await Promise.all(
            manifest.frames.map(async (frame, idx) => {
              const mesh = await createRgbdSplatMesh(frame, (loaded, total) => {
                progressMap.set(frame.id, { loaded, total });
                reportProgress();
              });
              mesh.opacity = idx === activeFrameIndex ? 1 : 0;
              mesh.visible = idx === activeFrameIndex;
              if (poemSlug === "ode-to-autumn") {
                mesh.recolor.setRGB(1.04, 1.02, 0.98);
              } else {
                mesh.recolor.setRGB(1.06, 1.08, 1.14);
              }
              created.push(mesh);
              const box = mesh.getBoundingBox(true);
              const measuredBounds = box.isEmpty() ? null : box3ToAtlasBounds(box);
              return { id: frame.id, mesh, measuredBounds };
            })
          );
        }

        if (cancelled) {
          created.forEach((m) => m.dispose());
          return;
        }

        blendWeightsRef.current = entries.map((_, idx) =>
          idx === activeFrameIndex ? 1 : 0
        );
        meshesRef.current = entries;
        setMeshes(entries);
        onLoadProgress?.(1);
        onReady?.(entries[0]?.measuredBounds ?? manifest.combinedBounds);
      } catch (err) {
        if (!cancelled) {
          onError?.(
            err instanceof Error ? err.message : "Failed to initialize Spark scene"
          );
        }
      }
    }

    loadAll();

    return () => {
      cancelled = true;
      created.forEach((m) => m.dispose());
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [manifest]);

  // Apply balanced initial camera composition
  useEffect(() => {
    if (initialPoseAppliedRef.current) return;
    const pose = getPoseForFrame(activeFrameIndex);
    if (!pose) return;

    const { camera: activeCam } = getThree();
    activeCam.position.copy(pose.position);
    activeCam.up.set(0, 1, 0);
    if (activeCam instanceof THREE.PerspectiveCamera) {
      activeCam.fov = pose.fovY;
      activeCam.updateProjectionMatrix();
    }
    activeCam.lookAt(pose.target);

    if (controlsRef.current) {
      controlsRef.current.target.copy(pose.target);
      controlsRef.current.update();
    }

    if (meshes.length > 0 && controlsRef.current) {
      initialPoseAppliedRef.current = true;
    }
  }, [activeFrameIndex, getPoseForFrame, getThree, meshes.length]);

  // Maintain balanced FOV on window resize
  useEffect(() => {
    const frame = manifest.frames[activeFrameIndex] ?? manifest.frames[0];
    if (!frame) return;

    const { camera: activeCam } = getThree();
    if (
      activeCam instanceof THREE.PerspectiveCamera &&
      !transitionRef.current.active
    ) {
      const targetFov = computeEffectiveFovY(
        frame.camera.fovY,
        frame.camera.aspect,
        size.width,
        size.height
      );
      if (Math.abs(activeCam.fov - targetFov) > 0.05) {
        activeCam.fov = targetFov;
        activeCam.updateProjectionMatrix();
      }
    }
  }, [activeFrameIndex, getThree, manifest.frames, size.height, size.width]);

  // Trigger smooth optical-portal zoom glide on stanza transition or view reset
  useEffect(() => {
    const prevFrameIdx = lastFrameIndexRef.current;
    const frameChanged = prevFrameIdx !== activeFrameIndex;
    const resetTriggered = lastResetSignalRef.current !== resetSignal;
    if (!frameChanged && !resetTriggered) return;

    lastFrameIndexRef.current = activeFrameIndex;
    lastResetSignalRef.current = resetSignal;

    userInteractingRef.current = false;
    zoomCooldownUntilRef.current = performance.now() + ZOOM_TRIGGER_COOLDOWN_MS;
    transitionLockUntilRef.current = performance.now() + 950;
    if (lastReportedApproachRef.current !== 0) {
      lastReportedApproachRef.current = 0;
      onZoomApproachProgress?.(0);
    }

    const pose = getPoseForFrame(activeFrameIndex);
    if (!pose || !controlsRef.current) return;

    const { camera: activeCam, scene: activeScene } = getThree();
    const currentFov =
      activeCam instanceof THREE.PerspectiveCamera ? activeCam.fov : pose.fovY;

    const transitionMode: "co-registered" | "independent" = resetTriggered
      ? "co-registered"
      : manifest.registrationMode ?? "independent";
    const direction: 1 | -1 = activeFrameIndex >= prevFrameIdx ? 1 : -1;

    if (transitionMode === "independent" && frameChanged) {
      const portalEl = portalCanvasRef.current;
      if (portalEl) {
        const w = gl.domElement.width;
        const h = gl.domElement.height;
        if (w > 0 && h > 0) {
          portalEl.width = w;
          portalEl.height = h;
          const ctx = portalEl.getContext("2d");
          if (ctx) {
            gl.render(activeScene, activeCam);
            ctx.drawImage(gl.domElement, 0, 0, w, h);
            portalEl.style.visibility = "visible";
            portalEl.style.opacity = "1";
            portalEl.style.transform = "scale(1)";
            portalStateRef.current = {
              active: true,
              elapsed: 0,
              duration: 1.05,
              settleDuration: 0.16,
              direction,
            };
          }
        }
      }

      const fwd = scratchForwardRef.current
        .copy(pose.target)
        .sub(pose.position)
        .normalize();
      const entryPos = pose.position.clone().addScaledVector(fwd, -direction * 2.2);
      const entryTarget = pose.target.clone().addScaledVector(fwd, -direction * 1.0);

      activeCam.position.copy(entryPos);
      if (activeCam instanceof THREE.PerspectiveCamera) {
        activeCam.fov = pose.fovY;
        activeCam.updateProjectionMatrix();
      }
      controlsRef.current.target.copy(entryTarget);
      controlsRef.current.update();

      const liveMeshes = meshesRef.current;
      liveMeshes.forEach((entry, idx) => {
        const active = idx === activeFrameIndex;
        entry.mesh.opacity = active ? 1 : 0;
        entry.mesh.visible = active;
        blendWeightsRef.current[idx] = active ? 1 : 0;
      });

      transitionRef.current = {
        active: true,
        mode: "independent",
        elapsed: 0,
        duration: 1.75,
        fromPos: entryPos,
        toPos: pose.position.clone(),
        fromTarget: entryTarget,
        toTarget: pose.target.clone(),
        fromFov: pose.fovY,
        toFov: pose.fovY,
      };
      return;
    }

    transitionRef.current = {
      active: true,
      mode: "co-registered",
      elapsed: 0,
      duration: resetTriggered ? 1.15 : 1.75,
      fromPos: activeCam.position.clone(),
      toPos: pose.position.clone(),
      fromTarget: controlsRef.current.target.clone(),
      toTarget: pose.target.clone(),
      fromFov: currentFov,
      toFov: pose.fovY,
    };
  }, [
    activeFrameIndex,
    getPoseForFrame,
    getThree,
    gl,
    manifest.registrationMode,
    onZoomApproachProgress,
    portalCanvasRef,
    resetSignal,
  ]);

  const activeFrame = manifest.frames[activeFrameIndex] ?? manifest.frames[0];
  const activeBounds = useMemo(() => {
    return (
      meshes[activeFrameIndex]?.measuredBounds ??
      activeFrame?.bounds ??
      manifest.combinedBounds ??
      null
    );
  }, [activeFrame?.bounds, activeFrameIndex, manifest.combinedBounds, meshes]);

  const nominalDist = activeFrame?.camera.focusDistance ?? 11.5;

  useFrame((state, delta) => {
    const dt = Math.min(delta, 0.05);
    const controls = controlsRef.current;
    const cam = state.camera;
    const tr = transitionRef.current;
    const portal = portalStateRef.current;

    // 0. Optical-portal cross-dissolve
    if (portal.active) {
      portal.elapsed += dt;
      const portalEl = portalCanvasRef.current;
      if (portalEl) {
        const total = portal.duration;
        const pNorm = Math.min(1, portal.elapsed / total);
        const scaleTarget = portal.direction === 1 ? 1.14 : 0.91;
        const scale = THREE.MathUtils.lerp(1, scaleTarget, pNorm);

        let opacity = 1;
        if (portal.elapsed > portal.settleDuration) {
          const fadeT = Math.min(
            1,
            (portal.elapsed - portal.settleDuration) /
              (total - portal.settleDuration)
          );
          const smoothFade = fadeT * fadeT * (3 - 2 * fadeT);
          opacity = 1 - smoothFade;
        }

        portalEl.style.opacity = opacity.toFixed(3);
        portalEl.style.transform = `scale(${scale.toFixed(4)})`;

        if (pNorm >= 1) {
          portal.active = false;
          portalEl.style.visibility = "hidden";
          portalEl.style.opacity = "0";
        }
      } else {
        portal.active = false;
      }
    }

    // 1. Camera glide interpolation
    if (tr.active && controls && !userInteractingRef.current) {
      tr.elapsed += dt;
      const rawT = Math.min(1, tr.elapsed / tr.duration);
      const ease =
        tr.mode === "independent"
          ? Math.sin(rawT * Math.PI * 0.5)
          : rawT * rawT * rawT * (rawT * (rawT * 6 - 15) + 10);

      cam.position.lerpVectors(tr.fromPos, tr.toPos, ease);
      controls.target.lerpVectors(tr.fromTarget, tr.toTarget, ease);
      if (cam instanceof THREE.PerspectiveCamera) {
        cam.fov = THREE.MathUtils.lerp(tr.fromFov, tr.toFov, ease);
        cam.updateProjectionMatrix();
      }
      controls.update();

      if (rawT >= 1) {
        tr.active = false;
      }
    }

    // 2. Scroll-zoom progression into the next stanza (or back on zoom-out)
    if (controls && !tr.active && performance.now() >= zoomCooldownUntilRef.current) {
      const dist = cam.position.distanceTo(controls.target);
      const startDist = nominalDist * 0.8;
      const triggerDist = Math.min(
        startDist - 0.6,
        Math.max(2.15, nominalDist * 0.58)
      );
      const prevTriggerDist = nominalDist * 1.48;

      if (activeFrameIndex < totalStanzas - 1) {
        const approach = THREE.MathUtils.clamp(
          (startDist - dist) / Math.max(1.2, startDist - triggerDist),
          0,
          1
        );

        if (Math.abs(approach - lastReportedApproachRef.current) > 0.03) {
          lastReportedApproachRef.current = approach;
          onZoomApproachProgress?.(approach);
        }

        if (dist <= triggerDist) {
          zoomCooldownUntilRef.current = performance.now() + ZOOM_TRIGGER_COOLDOWN_MS;
          lastReportedApproachRef.current = 0;
          onZoomApproachProgress?.(0);
          onZoomTransition?.("next");
        }
      } else if (lastReportedApproachRef.current !== 0) {
        lastReportedApproachRef.current = 0;
        onZoomApproachProgress?.(0);
      }

      if (activeFrameIndex > 0 && dist >= prevTriggerDist) {
        zoomCooldownUntilRef.current = performance.now() + ZOOM_TRIGGER_COOLDOWN_MS;
        onZoomTransition?.("prev");
      }
    }

    // 3. WASD / Q / E movement through the snowy forest
    if (controls && pressedKeysRef.current.size > 0) {
      const keys = pressedKeysRef.current;
      const forward = scratchForwardRef.current;
      const right = scratchRightRef.current;
      const move = scratchMoveRef.current;

      cam.getWorldDirection(forward);
      forward.y = 0;
      if (forward.lengthSq() > 1e-6) forward.normalize();

      right.crossVectors(forward, cam.up).normalize();
      move.set(0, 0, 0);

      if (keys.has("KeyW")) move.add(forward);
      if (keys.has("KeyS")) move.sub(forward);
      if (keys.has("KeyD")) move.add(right);
      if (keys.has("KeyA")) move.sub(right);
      if (keys.has("KeyE")) move.y += 0.6;
      if (keys.has("KeyQ")) move.y -= 0.6;

      if (move.lengthSq() > 0) {
        move.normalize().multiplyScalar(3.4 * dt);
        cam.position.add(move);
        controls.target.add(move);
        if (activeBounds) {
          clampPointToBounds(cam.position, activeBounds, 8.0);
          clampPointToBounds(controls.target, activeBounds, 8.0);
        }
        controls.update();
      }
    }
  });

  const snowCenter = activeFrame?.camera.lookTarget ?? [0, 5, -10];
  const maxDist = Math.max(22, nominalDist * 1.75);

  return (
    <>
      <Spark args={[sparkOptions]} />

      {meshes.map((entry) => (
        <primitive key={entry.id} object={entry.mesh} />
      ))}

      <WinterSnowMotes center={snowCenter} warm={poemSlug === "ode-to-autumn"} />

      <OrbitControls
        ref={controlsRef}
        enableDamping
        dampingFactor={0.055}
        enableZoom
        zoomSpeed={1.15}
        enableRotate
        rotateSpeed={0.58}
        enablePan
        panSpeed={0.75}
        minDistance={1.8}
        maxDistance={maxDist}
        minPolarAngle={0.22}
        maxPolarAngle={Math.PI * 0.68}
        onStart={() => {
          if (pointerDownRef.current) {
            userInteractingRef.current = true;
            transitionRef.current.active = false;
          } else if (performance.now() >= transitionLockUntilRef.current) {
            transitionRef.current.active = false;
          }
        }}
        onEnd={() => {
          userInteractingRef.current = false;
        }}
      />
    </>
  );
}

export default function SparkPoemStage(props: SparkPoemStageProps) {
  const firstCam = props.manifest.frames[0]?.camera;
  const portalCanvasRef = useRef<HTMLCanvasElement | null>(null);

  return (
    <div className="relative h-full w-full overflow-hidden">
      <Canvas
        dpr={[1, 2]}
        camera={{
          position: firstCam?.position ?? [0, 6, 0],
          fov: firstCam?.fovY ?? 58,
          near: 0.1,
          far: 450,
        }}
        gl={{
          antialias: false,
          powerPreference: "high-performance",
          toneMapping: THREE.ACESFilmicToneMapping,
          toneMappingExposure: 1.18,
        }}
        className="block h-full w-full"
      >
        <color attach="background" args={["#0b1118"]} />
        <SparkSceneGraph {...props} portalCanvasRef={portalCanvasRef} />
      </Canvas>

      {/* Seamless optical-portal zoom dissolve layer across stanza stops */}
      <canvas
        ref={portalCanvasRef}
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 z-[1] h-full w-full origin-center"
        style={{ visibility: "hidden", opacity: 0 }}
      />
    </div>
  );
}
