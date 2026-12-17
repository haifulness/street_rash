import type { StaticMap, StaticShape } from '@street-rash/sim';
import {
  BoxGeometry,
  BufferAttribute,
  BufferGeometry,
  CylinderGeometry,
  Euler,
  GridHelper,
  Group,
  Mesh,
  MeshStandardMaterial,
} from 'three';

const MATERIALS: Record<string, MeshStandardMaterial> = {
  ground: new MeshStandardMaterial({ color: 0x55585c, roughness: 0.95 }),
  bump: new MeshStandardMaterial({ color: 0xe8c547, roughness: 0.7 }),
  ramp: new MeshStandardMaterial({ color: 0xb5651d, roughness: 0.8 }),
  wall: new MeshStandardMaterial({ color: 0xa33b3b, roughness: 0.8 }),
  default: new MeshStandardMaterial({ color: 0x9aa3ad, roughness: 0.8 }),
};

/** Draw a static map exactly as the physics sees it. */
export function createMapView(map: StaticMap): Group {
  const group = new Group();
  for (const shape of map.shapes) group.add(shapeMesh(shape));
  const ground = map.shapes.find((s) => s.tag === 'ground');
  if (ground && ground.kind === 'box') {
    const size = Math.min(ground.halfExtents[0], ground.halfExtents[2]) * 2;
    const grid = new GridHelper(size, size / 4, 0x8a8f96, 0x6b7077);
    grid.position.set(ground.position[0], 0.01, ground.position[2]);
    group.add(grid);
  }
  return group;
}

function shapeMesh(shape: StaticShape): Mesh {
  if (shape.kind === 'trimesh') return trimeshMesh(shape);
  const material = MATERIALS[shape.tag ?? 'default'] ?? MATERIALS.default!;
  let mesh: Mesh;
  if (shape.kind === 'box') {
    const [hx, hy, hz] = shape.halfExtents;
    mesh = new Mesh(new BoxGeometry(hx * 2, hy * 2, hz * 2), material);
    const [rx, ry, rz] = shape.rotation ?? [0, 0, 0];
    mesh.setRotationFromEuler(new Euler(rx, ry, rz, 'XYZ'));
  } else {
    mesh = new Mesh(
      new CylinderGeometry(shape.radius, shape.radius, shape.halfLength * 2, 24),
      material,
    );
    mesh.setRotationFromEuler(new Euler(0, shape.yaw ?? 0, Math.PI / 2, 'XYZ'));
  }
  mesh.position.set(...shape.position);
  mesh.receiveShadow = true;
  mesh.castShadow = shape.tag !== 'ground';
  return mesh;
}

function trimeshMesh(shape: Extract<StaticShape, { kind: 'trimesh' }>): Mesh {
  const geometry = new BufferGeometry();
  geometry.setAttribute('position', new BufferAttribute(shape.vertices, 3));
  geometry.setIndex(new BufferAttribute(shape.indices, 1));
  geometry.computeVertexNormals();
  const mesh = new Mesh(geometry, MATERIALS[shape.tag ?? 'ground'] ?? MATERIALS.ground!);
  mesh.receiveShadow = true;
  return mesh;
}
