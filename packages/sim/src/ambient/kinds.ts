/** Ambient agents: traffic, people and animals that share the street with the riders. */
export const AGENT_KINDS = [
  'car',
  'scooter',
  'truck',
  'pedestrian',
  'jogger',
  'dog',
  'cow',
] as const;
export type AgentKind = (typeof AGENT_KINDS)[number];

/** What an agent is doing, for animation. */
export const AGENT_STATE = {
  /** Standing, parked or grazing. */
  IDLE: 0,
  /** Walking or driving. */
  MOVE: 1,
  /** Jogging, or a dog giving chase. */
  RUN: 2,
  /** Startled by a rider: stepping aside or freezing. */
  FLINCH: 3,
  /** Hit by a rider. */
  KNOCKED: 4,
} as const;

/** Per-agent layout of `SimSnapshot.agents`. */
export const AGENT = {
  /** position x, y, z (ground level) */
  POS: 0,
  /** heading, rad; 0 faces -Z, positive turns left */
  YAW: 3,
  /** forward speed, m/s */
  SPEED: 4,
  /** AGENT_STATE */
  STATE: 5,
  /** 1 when simulated and drawn, 0 when frozen beyond the activation radius */
  ACTIVE: 6,
  /** while KNOCKED: how far through it, 0 (just hit) to 1 (back on their feet) */
  KNOCKED: 7,
} as const;
export const AGENT_STRIDE = 8;

/** Agents farther than this from every rider are frozen, collide with nothing and are not drawn. */
export const ACTIVE_RADIUS = 150;

export interface KindSpec {
  /** Collider half extents: across, up, along. */
  half: readonly [number, number, number];
  /** Nominal speed, m/s (traffic: a factor of the lane's limit). */
  speed: number;
  /** Lateral offset from the lane or path, metres, + to the right. */
  lateral: number;
}

export const KIND: Record<AgentKind, KindSpec> = {
  car: { half: [0.9, 0.72, 2.25], speed: 1.0, lateral: 0 },
  scooter: { half: [0.35, 0.6, 0.95], speed: 1.08, lateral: 1.1 },
  truck: { half: [1.0, 1.3, 2.9], speed: 0.8, lateral: -0.15 },
  pedestrian: { half: [0.25, 0.85, 0.25], speed: 1.3, lateral: 0 },
  jogger: { half: [0.25, 0.85, 0.3], speed: 2.9, lateral: 0 },
  dog: { half: [0.18, 0.3, 0.45], speed: 0.8, lateral: 0 },
  cow: { half: [0.45, 0.75, 1.1], speed: 0.5, lateral: 0 },
};

export const isTraffic = (k: AgentKind) => k === 'car' || k === 'scooter' || k === 'truck';
export const isWalker = (k: AgentKind) => k === 'pedestrian' || k === 'jogger';
/** Agents a bike knocks over and rides through; the rest are solid and stop or throw the rider. */
export const isSmall = (k: AgentKind) => isWalker(k) || k === 'dog';
