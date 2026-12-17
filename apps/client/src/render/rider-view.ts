import type { SeatPose } from '@street-rash/shared';
import { RIDER_STATE } from '@street-rash/sim';
import { getWeapon, WEAPON_IDS } from '@street-rash/shared';
import {
  AdditiveAnimationBlendMode,
  AnimationAction,
  type AnimationClip,
  AnimationMixer,
  AnimationUtils,
  Color,
  Group,
  type Material,
  Mesh,
  MeshStandardMaterial,
  type Object3D,
  Quaternion,
  Vector3,
} from 'three';
import type { GLTF } from 'three/addons/loaders/GLTFLoader.js';
import { assetRoot, instantiate, LodSwitch } from './assets';

/** What the sim says the rider is doing (see RIDER_STATE and SNAPSHOT.RIDER_*). */
export interface RiderPose {
  state: number;
  /** 0..1 through that state */
  phase: number;
  /** feet, while off the bike */
  position: Vector3;
  yaw: number;
  /** Held weapon (index in WEAPON_IDS) and the swing: SWING phase, side (-1 left, 1 right), 0..1 progress. */
  weapon: number;
  swingPhase: number;
  swingSide: number;
  swingProgress: number;
}

/** Weapon models by weapon id (none for the bare hand). */
export type WeaponModels = ReadonlyMap<string, GLTF>;

/** Swing clips made additive once per rider model, so they play over any seated pose. */
const additiveSwings = new WeakMap<GLTF, AnimationClip[]>();

function swingClips(gltf: GLTF): AnimationClip[] {
  let clips = additiveSwings.get(gltf);
  if (!clips) {
    clips = gltf.animations
      .filter((c) => c.name.startsWith('swing_'))
      .map((c) => AnimationUtils.makeClipAdditive(c.clone(), 0));
    additiveSwings.set(gltf, clips);
  }
  return clips;
}

/** Speed the walk clip was authored at, m/s, and the sim's walking speed back to the bike. */
const WALK_CLIP_SPEED = 1.3;
const WALK_SPEED = 2.2;
/** A tumbling body turns over about once per this many metres. */
const TUMBLE_METRES = 2.2;

const Y = new Vector3(0, 1, 0);
const FORWARD = new Vector3(0, 0, -1);
const qYaw = new Quaternion();
const qRoll = new Quaternion();
const seatPos = new Vector3();
const seatRot = new Quaternion();
const seatScale = new Vector3();

/**
 * The rider: a human model of its own, not part of the bike. It sits on the bike's seat while riding
 * and, after a crash, follows the sim's rider: thrown and tumbling, down, getting up, walking back,
 * standing the bike up and climbing on.
 */
export class RiderView {
  /** Placed in world space: add it to the scene, not to the bike. */
  readonly root = new Group();
  private readonly mixer: AnimationMixer;
  private readonly actions = new Map<string, AnimationAction>();
  private readonly lod: LodSwitch;
  private tumble = 0;
  private readonly lastPos = new Vector3();
  private readonly hands: Record<'L' | 'R', Object3D | undefined>;
  private weaponId = -1;
  private weapon: Object3D | undefined;
  /** The hand the weapon model is attached to, or null when it needs attaching. */
  private hand: 'L' | 'R' | null = null;

  constructor(
    gltf: GLTF,
    outfit: number,
    private readonly seatPose: SeatPose,
    private readonly weapons: WeaponModels = new Map(),
  ) {
    const model = assetRoot(instantiate(gltf));
    // The model keeps its own facing rotation; the root carries the placement.
    model.position.set(0, 0, 0);
    this.root.add(model);
    this.root.name = 'rider';
    dressRider(model, outfit);
    this.lod = new LodSwitch(model);
    this.mixer = new AnimationMixer(model);
    for (const clip of gltf.animations) {
      if (!clip.name.startsWith('swing_')) this.actions.set(clip.name, this.mixer.clipAction(clip));
    }
    for (const clip of swingClips(gltf)) {
      const action = this.mixer.clipAction(clip);
      action.blendMode = AdditiveAnimationBlendMode;
      this.actions.set(clip.name, action);
    }
    this.hands = {
      L: model.getObjectByName('socket_hand_L'),
      R: model.getObjectByName('socket_hand_R'),
    };
  }

  /** Put the held weapon's model in the hand that swings (the right one at rest). */
  private holdWeapon(index: number, side: number): void {
    if (index !== this.weaponId) {
      this.weaponId = index;
      this.weapon?.removeFromParent();
      const def = getWeapon(WEAPON_IDS[index] ?? 'hand');
      const gltf = def.model ? this.weapons.get(def.id) : undefined;
      this.weapon = gltf ? assetRoot(instantiate(gltf)) : undefined;
      this.weapon?.traverse((n) => {
        if (n instanceof Mesh) n.castShadow = true;
      });
      this.weapon?.position.set(0, 0, 0);
      this.hand = null;
    }
    const hand = side < 0 ? 'L' : 'R';
    if (this.weapon && hand !== this.hand) {
      this.hand = hand;
      this.hands[hand]?.add(this.weapon);
    }
  }

  update(pose: RiderPose, seat: Object3D, dt: number, cameraDistance: number): void {
    this.lod.update(cameraDistance);
    seat.matrixWorld.decompose(seatPos, seatRot, seatScale);
    qYaw.setFromAxisAngle(Y, pose.yaw);
    const { state, phase } = pose;

    this.holdWeapon(pose.weapon, pose.swingSide);
    if (state === RIDER_STATE.RIDING) {
      this.root.position.copy(seatPos);
      this.root.quaternion.copy(seatRot);
      this.tumble = 0;
      const clips: [string, number, number | null][] = [[this.seatPose, 1, 0]];
      // Wind-up, active and follow-through (SWING 1..3) play the swing over the seated pose.
      if (pose.swingPhase >= 1 && pose.swingPhase <= 3) {
        const name = pose.swingSide < 0 ? 'swing_L' : 'swing_R';
        clips.push([name, 1, pose.swingProgress * this.duration(name)]);
      }
      this.play(clips, dt);
      return;
    }

    if (state === RIDER_STATE.MOUNTING) {
      // Swing up from beside the bike onto the seat.
      const t = phase * phase * (3 - 2 * phase);
      this.root.position.copy(pose.position).lerp(seatPos, t);
      this.root.quaternion.copy(qYaw).slerp(seatRot, t);
      const lift = this.actions.get('lift');
      this.play(
        [
          ['lift', 1 - t, lift ? lift.getClip().duration : 0],
          [this.seatPose, t, 0],
        ],
        dt,
      );
      return;
    }

    this.root.position.copy(pose.position);
    if (state === RIDER_STATE.THROWN) {
      // Roll over and over along the way the body slides.
      this.tumble += (this.lastPos.distanceTo(pose.position) / TUMBLE_METRES) * Math.PI * 2;
    } else if (state === RIDER_STATE.DOWN) {
      // Come to rest lying on the side the clip lies on.
      const rest = Math.round(this.tumble / (Math.PI * 2)) * Math.PI * 2;
      this.tumble += (rest - this.tumble) * Math.min(1, dt * 8);
    } else {
      this.tumble = 0;
    }
    this.lastPos.copy(pose.position);
    qRoll.setFromAxisAngle(FORWARD, this.tumble);
    this.root.quaternion.copy(qYaw).multiply(qRoll);

    if (state === RIDER_STATE.THROWN || state === RIDER_STATE.DOWN) this.play([['down', 1, 0]], dt);
    else if (state === RIDER_STATE.GETTING_UP)
      this.play([['getup', 1, phase * this.duration('getup')]], dt);
    else if (state === RIDER_STATE.WALKING)
      this.play([['walk', 1, null]], dt * (WALK_SPEED / WALK_CLIP_SPEED));
    else if (state === RIDER_STATE.LIFTING)
      this.play([['lift', 1, phase * this.duration('lift')]], dt);
  }

  private duration(name: string): number {
    return this.actions.get(name)?.getClip().duration ?? 0;
  }

  /**
   * Show these clips at these weights. A time holds the clip at that point (the sim drives it);
   * null lets it run (looping clips).
   */
  private play(clips: [name: string, weight: number, time: number | null][], dt: number): void {
    const used = new Set<AnimationAction>();
    for (const [name, weight, time] of clips) {
      const action = this.actions.get(name);
      if (!action) continue;
      used.add(action);
      if (!action.isRunning()) action.play();
      action.enabled = true;
      action.setEffectiveWeight(weight);
      action.paused = time !== null;
      if (time !== null) action.time = Math.min(time, action.getClip().duration);
    }
    for (const action of this.actions.values()) {
      if (!used.has(action) && action.isScheduled()) action.stop();
    }
    this.mixer.update(dt);
  }
}

interface Outfit {
  jacket: number[];
  pants: number[];
  gloves: number[];
  boots: number[];
  helmet: number[];
}

/** Gives this rider its own copies of the outfit materials, coloured from the model's outfit presets. */
export function dressRider(rider: Object3D, outfit: number): void {
  const outfits = (rider.userData['outfits'] as Outfit[] | undefined) ?? [];
  const preset = outfits.length ? outfits[outfit % outfits.length] : undefined;
  const copies = new Map<Material, Material>();
  rider.traverse((n) => {
    if (!(n instanceof Mesh)) return;
    n.castShadow = true;
    // Skinned bounds are the bind pose; the seated pose can leave them, so never cull.
    n.frustumCulled = false;
    if (!preset) return;
    const mat = n.material as Material;
    let copy = copies.get(mat);
    if (!copy) {
      copy = mat.clone();
      const slot = mat.name.replace(/^M_/, '') as keyof Outfit;
      const rgb = preset[slot];
      if (rgb && copy instanceof MeshStandardMaterial)
        copy.color = new Color().setRGB(rgb[0]!, rgb[1]!, rgb[2]!);
      copies.set(mat, copy);
    }
    n.material = copy;
  });
}
