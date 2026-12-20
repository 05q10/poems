import * as THREE from "three";
import type { AtlasBounds, AtlasFrameAsset } from "./types";

export interface CameraViewPose {
  position: THREE.Vector3;
  target: THREE.Vector3;
  fovY: number;
}

/**
 * Compute an undistorted vertical FOV that fills the viewport cleanly across
 * arbitrary aspect ratios without black margins or stretching.
 */
export function computeEffectiveFovY(
  baseFovY: number,
  sourceAspect: number,
  viewportWidth: number,
  viewportHeight: number,
  overscanFill = 0.96
): number {
  if (viewportWidth <= 0 || viewportHeight <= 0 || sourceAspect <= 0) {
    return baseFovY;
  }

  const viewAspect = viewportWidth / viewportHeight;
  const halfFovYRad = THREE.MathUtils.degToRad(baseFovY * 0.5);
  const tanHalfFovY = Math.tan(halfFovYRad);
  const tanHalfFovX = tanHalfFovY * sourceAspect;

  let effectiveTanHalfY: number;
  if (viewAspect >= sourceAspect) {
    effectiveTanHalfY = (tanHalfFovX / viewAspect) * overscanFill;
  } else {
    effectiveTanHalfY = tanHalfFovY * overscanFill;
  }

  const fovDeg = THREE.MathUtils.radToDeg(2 * Math.atan(effectiveTanHalfY));
  return THREE.MathUtils.clamp(fovDeg, 18, 65);
}

/**
 * Derive a balanced, front-facing camera pose from Atlas camera metadata
 * anchored near the subject depth so orbiting and scroll-zoom stay centered
 * on the foreground scene rather than distant sky points.
 */
export function computeBalancedCameraPose(
  frame: AtlasFrameAsset,
  measuredBounds: AtlasBounds | null,
  viewportWidth: number,
  viewportHeight: number
): CameraViewPose {
  const { position, forward, lookTarget, fovY, aspect, focusDistance } = frame.camera;

  const camPos = new THREE.Vector3(position[0], position[1], position[2]);
  const camFwd = new THREE.Vector3(forward[0], forward[1], forward[2]).normalize();

  let target: THREE.Vector3;
  if (typeof focusDistance === "number" && focusDistance > 1.0) {
    target = camPos.clone().addScaledVector(camFwd, focusDistance);
  } else {
    const bounds = measuredBounds ?? frame.bounds;
    const center = new THREE.Vector3(
      bounds.center[0],
      bounds.center[1],
      bounds.center[2]
    );
    const distAlongAxis = THREE.MathUtils.clamp(
      center.clone().sub(camPos).dot(camFwd),
      8.0,
      16.0
    );
    target = camPos.clone().addScaledVector(camFwd, distAlongAxis);
    if (lookTarget) {
      const explicitLook = new THREE.Vector3(lookTarget[0], lookTarget[1], lookTarget[2]);
      if (explicitLook.distanceTo(camPos) < 25) {
        target.copy(explicitLook);
      }
    }
  }

  const effectiveFovY = computeEffectiveFovY(
    fovY,
    aspect,
    viewportWidth,
    viewportHeight
  );

  return {
    position: camPos,
    target,
    fovY: effectiveFovY,
  };
}

export function box3ToAtlasBounds(box: THREE.Box3): AtlasBounds {
  const center = new THREE.Vector3();
  const size = new THREE.Vector3();
  box.getCenter(center);
  box.getSize(size);
  return {
    min: [box.min.x, box.min.y, box.min.z],
    max: [box.max.x, box.max.y, box.max.z],
    center: [center.x, center.y, center.z],
    centroid: [center.x, center.y, center.z],
    radius: size.length() * 0.5,
  };
}

export function clampPointToBounds(
  point: THREE.Vector3,
  bounds: AtlasBounds,
  padding = 6.0
): void {
  point.x = THREE.MathUtils.clamp(
    point.x,
    bounds.min[0] - padding,
    bounds.max[0] + padding
  );
  point.y = THREE.MathUtils.clamp(
    point.y,
    Math.max(bounds.min[1] - 0.5, -1.0),
    bounds.max[1] + padding * 0.6
  );
  point.z = THREE.MathUtils.clamp(
    point.z,
    bounds.min[2] - padding,
    bounds.max[2] + padding
  );
}
