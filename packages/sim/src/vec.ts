/** Small allocation-light vector helpers; the sim avoids a math library to stay dependency-free. */
export interface V3 {
  x: number;
  y: number;
  z: number;
}
export interface Quat {
  x: number;
  y: number;
  z: number;
  w: number;
}

export const v3 = (x = 0, y = 0, z = 0): V3 => ({ x, y, z });
export const add = (a: V3, b: V3): V3 => v3(a.x + b.x, a.y + b.y, a.z + b.z);
export const sub = (a: V3, b: V3): V3 => v3(a.x - b.x, a.y - b.y, a.z - b.z);
export const scale = (a: V3, s: number): V3 => v3(a.x * s, a.y * s, a.z * s);
export const dot = (a: V3, b: V3): number => a.x * b.x + a.y * b.y + a.z * b.z;
export const cross = (a: V3, b: V3): V3 =>
  v3(a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x);
export const length = (a: V3): number => Math.sqrt(dot(a, a));
export function normalize(a: V3, fallback: V3 = v3(0, 1, 0)): V3 {
  const len = length(a);
  return len > 1e-9 ? scale(a, 1 / len) : fallback;
}
/** Remove the component of `a` along unit vector `n`. */
export const projectOnPlane = (a: V3, n: V3): V3 => sub(a, scale(n, dot(a, n)));

/** Rotate vector `v` by unit quaternion `q`. */
export function rotate(q: Quat, v: V3): V3 {
  // t = 2 * (q.xyz × v); v' = v + w t + q.xyz × t
  const tx = 2 * (q.y * v.z - q.z * v.y);
  const ty = 2 * (q.z * v.x - q.x * v.z);
  const tz = 2 * (q.x * v.y - q.y * v.x);
  return v3(
    v.x + q.w * tx + (q.y * tz - q.z * ty),
    v.y + q.w * ty + (q.z * tx - q.x * tz),
    v.z + q.w * tz + (q.x * ty - q.y * tx),
  );
}

/** Rotation of `yaw` radians about +Y. */
export const yawQuat = (yaw: number): Quat => ({
  x: 0,
  y: Math.sin(yaw / 2),
  z: 0,
  w: Math.cos(yaw / 2),
});

/** Quaternion from Euler angles in XYZ order (same convention as Three.js). */
export function eulerQuat(x: number, y: number, z: number): Quat {
  const c1 = Math.cos(x / 2),
    c2 = Math.cos(y / 2),
    c3 = Math.cos(z / 2);
  const s1 = Math.sin(x / 2),
    s2 = Math.sin(y / 2),
    s3 = Math.sin(z / 2);
  return {
    x: s1 * c2 * c3 + c1 * s2 * s3,
    y: c1 * s2 * c3 - s1 * c2 * s3,
    z: c1 * c2 * s3 + s1 * s2 * c3,
    w: c1 * c2 * c3 - s1 * s2 * s3,
  };
}

export const WORLD_UP: Readonly<V3> = Object.freeze(v3(0, 1, 0));
/** Local axes of a bike: forward is -Z, right is +X, up is +Y. */
export const LOCAL_FORWARD: Readonly<V3> = Object.freeze(v3(0, 0, -1));
export const LOCAL_RIGHT: Readonly<V3> = Object.freeze(v3(1, 0, 0));

/** Frame-rate independent smoothing factor for exponential approach at `rate` per second. */
export const smoothing = (rate: number, dt: number): number => 1 - Math.exp(-rate * dt);
export const clamp = (v: number, min: number, max: number): number =>
  Math.min(max, Math.max(min, v));
