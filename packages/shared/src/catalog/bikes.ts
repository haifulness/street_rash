/** 1–10 ratings shown to players; converted to physics values by `computeStats`. */
export interface Ratings {
  accel: number;
  topSpeed: number;
  handling: number;
  brakes: number;
  durability: number;
}

export type SeatPose = 'upright' | 'sport_tuck' | 'cruiser';

export interface BikeModel {
  id: string;
  name: string;
  /** Real-world class the design is based on. */
  className: string;
  ratings: Ratings;
  /** Wet weight of the bike alone. */
  massKg: number;
  /** Metres between axles. */
  wheelbase: number;
  /** Overall tyre radius in metres (rim + tyre). */
  wheelRadiusFront: number;
  wheelRadiusRear: number;
  seatPose: SeatPose;
  /** In-game cash; 0 means the free starter bike. */
  price: number;
}

/** Bike roster. Values follow docs/bike-design.md; prices are placeholders until the economy pass. */
export const BIKES = [
  {
    id: 'sparrow-110',
    name: 'Sparrow 110',
    className: 'Underbone / step-through',
    ratings: { accel: 4, topSpeed: 3, handling: 8, brakes: 4, durability: 4 },
    massKg: 100,
    wheelbase: 1.23,
    wheelRadiusFront: 0.29,
    wheelRadiusRear: 0.29,
    seatPose: 'upright',
    price: 0,
  },
  {
    id: 'workhorse-125',
    name: 'Workhorse 125',
    className: 'Commuter standard',
    ratings: { accel: 4, topSpeed: 4, handling: 6, brakes: 4, durability: 7 },
    massKg: 115,
    wheelbase: 1.25,
    wheelRadiusFront: 0.31,
    wheelRadiusRear: 0.31,
    seatPose: 'upright',
    price: 2000,
  },
  {
    id: 'piazza-150',
    name: 'Piazza 150',
    className: 'Big-body scooter',
    ratings: { accel: 6, topSpeed: 4, handling: 6, brakes: 5, durability: 4 },
    massKg: 150,
    wheelbase: 1.38,
    wheelRadiusFront: 0.24,
    wheelRadiusRear: 0.24,
    seatPose: 'upright',
    price: 3500,
  },
  {
    id: 'trailhound-250',
    name: 'Trailhound 250',
    className: 'Dual-sport',
    ratings: { accel: 5, topSpeed: 5, handling: 7, brakes: 5, durability: 7 },
    massKg: 145,
    wheelbase: 1.44,
    wheelRadiusFront: 0.35,
    wheelRadiusRear: 0.32,
    seatPose: 'upright',
    price: 6000,
  },
  {
    id: 'pulse-200',
    name: 'Pulse 200',
    className: 'Sport commuter naked',
    ratings: { accel: 6, topSpeed: 6, handling: 6, brakes: 6, durability: 5 },
    massKg: 155,
    wheelbase: 1.36,
    wheelRadiusFront: 0.3,
    wheelRadiusRear: 0.3,
    seatPose: 'upright',
    price: 7500,
  },
  {
    id: 'thumper-350',
    name: 'Thumper 350',
    className: 'Classic single',
    ratings: { accel: 5, topSpeed: 5, handling: 4, brakes: 5, durability: 9 },
    massKg: 195,
    wheelbase: 1.39,
    wheelRadiusFront: 0.33,
    wheelRadiusRear: 0.32,
    seatPose: 'upright',
    price: 9000,
  },
  {
    id: 'boulevard-500',
    name: 'Boulevard 500',
    className: 'Cruiser',
    ratings: { accel: 6, topSpeed: 6, handling: 3, brakes: 5, durability: 9 },
    massKg: 190,
    wheelbase: 1.49,
    wheelRadiusFront: 0.31,
    wheelRadiusRear: 0.31,
    seatPose: 'cruiser',
    price: 12000,
  },
  {
    id: 'dirtstreet-690',
    name: 'Dirtstreet 690',
    className: 'Supermoto',
    ratings: { accel: 8, topSpeed: 6, handling: 10, brakes: 8, durability: 5 },
    massKg: 150,
    wheelbase: 1.48,
    wheelRadiusFront: 0.3,
    wheelRadiusRear: 0.3,
    seatPose: 'upright',
    price: 16000,
  },
  {
    id: 'rogue-800',
    name: 'Rogue 800',
    className: 'Scrambler / café racer',
    ratings: { accel: 7, topSpeed: 7, handling: 7, brakes: 7, durability: 6 },
    massKg: 185,
    wheelbase: 1.45,
    wheelRadiusFront: 0.32,
    wheelRadiusRear: 0.3,
    seatPose: 'upright',
    price: 20000,
  },
  {
    id: 'striker-900',
    name: 'Striker 900',
    className: 'Naked streetfighter',
    ratings: { accel: 9, topSpeed: 8, handling: 7, brakes: 8, durability: 5 },
    massKg: 190,
    wheelbase: 1.4,
    wheelRadiusFront: 0.3,
    wheelRadiusRear: 0.31,
    seatPose: 'sport_tuck',
    price: 28000,
  },
  {
    id: 'apex-1000',
    name: 'Apex 1000',
    className: 'Supersport',
    ratings: { accel: 10, topSpeed: 10, handling: 5, brakes: 9, durability: 3 },
    massKg: 200,
    wheelbase: 1.4,
    wheelRadiusFront: 0.3,
    wheelRadiusRear: 0.32,
    seatPose: 'sport_tuck',
    price: 40000,
  },
] as const satisfies readonly BikeModel[];

export type BikeId = (typeof BIKES)[number]['id'];

export const STARTER_BIKE_ID: BikeId = 'sparrow-110';

export function getBike(id: string): BikeModel {
  const bike = BIKES.find((b) => b.id === id);
  if (!bike) throw new RangeError(`Unknown bike id: ${id}`);
  return bike;
}
