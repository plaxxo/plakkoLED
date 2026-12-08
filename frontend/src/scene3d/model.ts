export interface Vec3 {
  x: number;
  y: number;
  z: number;
}

export interface RoomModel {

  width: number;
  depth: number;
  height: number;
}


export interface StripModel {
  id: string;
  name: string;

  deviceId: string | null;

  ledCount: number;

  points: Vec3[];

  segmentColors: (string | null)[];
}

export interface LineObjectModel {
  id: string;
  kind: "line";
  name: string;
  points: Vec3[];
}

export interface BoxObjectModel {
  id: string;
  kind: "box";
  name: string;
  center: Vec3;
  size: Vec3;
}

export interface PointObjectModel {
  id: string;
  kind: "point";
  name: string;
  position: Vec3;
}

export type ObjectModel = LineObjectModel | BoxObjectModel | PointObjectModel;

export interface SceneModel {
  version: number;
  room: RoomModel;
  strips: StripModel[];
  objects: ObjectModel[];
}

export type EntityId = string;


export const GRID_SNAP = 0.05;

export const SCENE_VERSION = 1;

export function createDefaultScene(): SceneModel {
  return {
    version: SCENE_VERSION,
    room: { width: 5, depth: 4, height: 2.8 },
    strips: [],
    objects: [],
  };
}

export function newId(): string {
  return crypto.randomUUID();
}

export function snap(value: number): number {
  return Math.round(value / GRID_SNAP) * GRID_SNAP;
}

export function snapVec3(v: Vec3): Vec3 {
  return { x: snap(v.x), y: snap(v.y), z: snap(v.z) };
}

export function cloneVec3(v: Vec3): Vec3 {
  return { x: v.x, y: v.y, z: v.z };
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}


export function clampToRoom(p: Vec3, room: RoomModel): Vec3 {
  return {
    x: clamp(p.x, 0, room.width),
    y: clamp(p.y, 0, room.height),
    z: clamp(p.z, 0, room.depth),
  };
}

export function stripSegmentCount(strip: StripModel): number {
  return Math.max(0, strip.points.length - 1);
}


export function syncSegmentColors(strip: StripModel): void {
  const count = stripSegmentCount(strip);
  if (strip.segmentColors.length > count) {
    strip.segmentColors.length = count;
  } else {
    while (strip.segmentColors.length < count) {
      strip.segmentColors.push(null);
    }
  }
}

function cloneModel(model: SceneModel): SceneModel {
  return JSON.parse(JSON.stringify(model)) as SceneModel;
}


export function withRoom(model: SceneModel, room: RoomModel): SceneModel {
  const next = cloneModel(model);
  next.room = {
    width: clamp(room.width, 1, 50),
    depth: clamp(room.depth, 1, 50),
    height: clamp(room.height, 1, 10),
  };

  for (const strip of next.strips) {
    strip.points = strip.points.map((p) => clampToRoom(p, next.room));
    syncSegmentColors(strip);
  }
  for (const obj of next.objects) {
    if (obj.kind === "box") {
      obj.center = clampToRoom(obj.center, next.room);
    } else if (obj.kind === "point") {
      obj.position = clampToRoom(obj.position, next.room);
    } else {
      obj.points = obj.points.map((p) => clampToRoom(p, next.room));
    }
  }
  return next;
}

export function addStrip(
  model: SceneModel,
  points: Vec3[],
  ledCount = 30,
): { model: SceneModel; stripId: EntityId } {
  const next = cloneModel(model);
  const strip: StripModel = {
    id: newId(),
    name: `Stripe ${next.strips.length + 1}`,
    deviceId: null,
    ledCount,
    points: points.map(cloneVec3),
    segmentColors: [],
  };
  syncSegmentColors(strip);
  next.strips.push(strip);
  return { model: next, stripId: strip.id };
}

export function addLine(model: SceneModel, points: Vec3[]): { model: SceneModel; id: EntityId } {
  const next = cloneModel(model);
  next.objects.push({
    id: newId(),
    kind: "line",
    name: `Linie ${next.objects.length + 1}`,
    points: points.map(cloneVec3),
  });
  return { model: next, id: next.objects[next.objects.length - 1].id };
}

export function addBox(model: SceneModel, center: Vec3): { model: SceneModel; id: EntityId } {
  const next = cloneModel(model);
  next.objects.push({
    id: newId(),
    kind: "box",
    name: `Box ${next.objects.length + 1}`,
    center: clampToRoom(center, next.room),
    size: { x: 0.5, y: 0.5, z: 0.5 },
  });
  return { model: next, id: next.objects[next.objects.length - 1].id };
}

export function addPoint(model: SceneModel, position: Vec3): { model: SceneModel; id: EntityId } {
  const next = cloneModel(model);
  next.objects.push({
    id: newId(),
    kind: "point",
    name: `Punkt ${next.objects.length + 1}`,
    position: clampToRoom(position, next.room),
  });
  return { model: next, id: next.objects[next.objects.length - 1].id };
}

export function removeEntity(model: SceneModel, id: EntityId): SceneModel {
  const next = cloneModel(model);
  next.strips = next.strips.filter((s) => s.id !== id);
  next.objects = next.objects.filter((o) => o.id !== id);
  return next;
}


export function moveEntity(model: SceneModel, id: EntityId, delta: Vec3): SceneModel {
  const next = cloneModel(model);
  const strip = next.strips.find((s) => s.id === id);
  if (strip) {
    strip.points = strip.points.map((p) =>
      clampToRoom({ x: p.x + delta.x, y: p.y + delta.y, z: p.z + delta.z }, next.room),
    );
    return next;
  }
  const obj = next.objects.find((o) => o.id === id);
  if (obj) {
    if (obj.kind === "box") {
      obj.center = clampToRoom(
        { x: obj.center.x + delta.x, y: obj.center.y + delta.y, z: obj.center.z + delta.z },
        next.room,
      );
    } else if (obj.kind === "point") {
      obj.position = clampToRoom(
        { x: obj.position.x + delta.x, y: obj.position.y + delta.y, z: obj.position.z + delta.z },
        next.room,
      );
    } else {
      obj.points = obj.points.map((p) =>
        clampToRoom({ x: p.x + delta.x, y: p.y + delta.y, z: p.z + delta.z }, next.room),
      );
    }
  }
  return next;
}

export interface StripPatch {
  name?: string;
  deviceId?: string | null;
  ledCount?: number;
}

export function patchStrip(model: SceneModel, id: EntityId, patch: StripPatch): SceneModel {
  const next = cloneModel(model);
  const strip = next.strips.find((s) => s.id === id);
  if (!strip) return model;
  if (patch.name !== undefined) strip.name = patch.name;
  if (patch.deviceId !== undefined) strip.deviceId = patch.deviceId;
  if (patch.ledCount !== undefined) {
    strip.ledCount = Math.max(1, Math.min(1000, Math.round(patch.ledCount)));
  }
  return next;
}

export function setSegmentColor(
  model: SceneModel,
  stripId: EntityId,
  segmentIndex: number,
  color: string | null,
): SceneModel {
  const next = cloneModel(model);
  const strip = next.strips.find((s) => s.id === stripId);
  if (!strip) return model;
  syncSegmentColors(strip);
  if (segmentIndex >= 0 && segmentIndex < strip.segmentColors.length) {
    strip.segmentColors[segmentIndex] = color;
  }
  return next;
}

export function renameObject(model: SceneModel, id: EntityId, name: string): SceneModel {
  const next = cloneModel(model);
  const obj = next.objects.find((o) => o.id === id);
  if (obj) obj.name = name;
  return next;
}


function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function parseVec3(value: unknown, fallback: Vec3): Vec3 {
  if (!isRecord(value)) return fallback;
  const num = (v: unknown): number => (typeof v === "number" && isFinite(v) ? v : 0);
  return { x: num(value.x), y: num(value.y), z: num(value.z) };
}

function parseColor(value: unknown): string | null {
  return typeof value === "string" && /^#[0-9a-fA-F]{6}$/.test(value) ? value : null;
}


export function normalizeScene(raw: unknown): SceneModel {
  const scene = createDefaultScene();
  if (!isRecord(raw)) return scene;

  const room = isRecord(raw.room) ? raw.room : {};
  scene.room = {
    width: clamp(typeof room.width === "number" ? room.width : 5, 1, 50),
    depth: clamp(typeof room.depth === "number" ? room.depth : 4, 1, 50),
    height: clamp(typeof room.height === "number" ? room.height : 2.8, 1, 10),
  };

  if (Array.isArray(raw.strips)) {
    for (const item of raw.strips) {
      if (!isRecord(item) || typeof item.id !== "string") continue;
      const points = Array.isArray(item.points)
        ? item.points.map((p) => parseVec3(p, { x: 0, y: 0, z: 0 }))
        : [];
      if (points.length < 2) continue;
      const strip: StripModel = {
        id: item.id,
        name: typeof item.name === "string" ? item.name : "Stripe",
        deviceId: typeof item.deviceId === "string" ? item.deviceId : null,
        ledCount: typeof item.ledCount === "number" ? Math.max(1, Math.round(item.ledCount)) : 30,
        points: points.map((p) => clampToRoom(snapVec3(p), scene.room)),
        segmentColors: [],
      };
      syncSegmentColors(strip);
      const colors = Array.isArray(item.segmentColors) ? item.segmentColors : [];
      for (let i = 0; i < strip.segmentColors.length; i++) {
        strip.segmentColors[i] = parseColor(colors[i]);
      }
      scene.strips.push(strip);
    }
  }

  if (Array.isArray(raw.objects)) {
    for (const item of raw.objects) {
      if (!isRecord(item) || typeof item.id !== "string") continue;
      const name = typeof item.name === "string" ? item.name : "Objekt";
      if (item.kind === "box") {
        scene.objects.push({
          id: item.id,
          kind: "box",
          name,
          center: clampToRoom(snapVec3(parseVec3(item.center, { x: 0, y: 0, z: 0 })), scene.room),
          size: parseVec3(item.size, { x: 0.5, y: 0.5, z: 0.5 }),
        });
      } else if (item.kind === "point") {
        scene.objects.push({
          id: item.id,
          kind: "point",
          name,
          position: clampToRoom(snapVec3(parseVec3(item.position, { x: 0, y: 0, z: 0 })), scene.room),
        });
      } else if (item.kind === "line") {
        const points = Array.isArray(item.points)
          ? item.points.map((p) => parseVec3(p, { x: 0, y: 0, z: 0 }))
          : [];
        if (points.length < 2) continue;
        scene.objects.push({
          id: item.id,
          kind: "line",
          name,
          points: points.map((p) => clampToRoom(snapVec3(p), scene.room)),
        });
      }
    }
  }

  return scene;
}
