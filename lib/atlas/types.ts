export interface AtlasBounds {
  min: [number, number, number];
  max: [number, number, number];
  center: [number, number, number];
  centroid: [number, number, number];
  radius: number;
}

export interface AtlasIntrinsics {
  fx: number;
  fy: number;
  cx: number;
  cy: number;
  width: number;
  height: number;
}

export interface AtlasCameraPose {
  coordinateSystem: "rub" | string;
  intrinsics: AtlasIntrinsics;
  fovY: number;
  aspect: number;
  position: [number, number, number];
  quaternion: [number, number, number, number];
  forward: [number, number, number];
  up: [number, number, number];
  lookTarget: [number, number, number];
  centerTarget: [number, number, number];
  focusDistance?: number;
}

export interface AtlasFrameAsset {
  id: string;
  stanzaNumber?: number;
  label: string;
  index: number;
  sessionId?: string;
  sourceImage: string;
  splatBinUrl: string;
  pointCount: number;
  bytesPerPoint: number;
  stride: number;
  bounds: AtlasBounds;
  camera: AtlasCameraPose;
}

export interface AtlasSplatAsset {
  id: string;
  url: string;
  format: string;
  index: number;
  sessionId?: string;
}

export interface AtlasManifest {
  version: number;
  sceneId: string;
  coordinateSystem: string;
  registrationMode?: "co-registered" | "independent";
  renderMode: "splat" | "rgbd";
  splats: AtlasSplatAsset[];
  combinedBounds: AtlasBounds | null;
  frames: AtlasFrameAsset[];
}
