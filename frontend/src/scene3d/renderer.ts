import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { LineSegments2 } from "three/addons/lines/LineSegments2.js";
import { Line2 } from "three/addons/lines/Line2.js";
import { LineGeometry } from "three/addons/lines/LineGeometry.js";
import { LineMaterial } from "three/addons/lines/LineMaterial.js";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";

import {
  EntityId,
  RoomModel,
  SceneModel,
  StripModel,
  Vec3,
  clampToRoom,
  snapVec3,
} from "./model";
import { DeviceState } from "./api";

export interface RenderContext {
  model: SceneModel;
  selectedId: EntityId | null;

  stateById: Map<string, DeviceState | null>;
}

interface PickProxy {
  id: EntityId;
  object: THREE.Object3D;
}

const BG_COLOR = 0x07090d;

const WIRE_COLOR = 0x5f7494;

const GRID_COLOR = 0x151b26;
const FLOOR_COLOR = 0x0d1117;

const LINE_COLOR = 0x9aa5b8;
const POINT_COLOR = 0xb7c0d0;

const SELECT_COLOR = 0x00d5ff;

const STRIP_DEFAULT_COLOR = "#ffd9a0";

const STRIP_OFF_COLOR = "#2a2f3a";

export class SceneRenderer {
  readonly scene = new THREE.Scene();

  readonly camera: THREE.PerspectiveCamera;

  readonly controls: OrbitControls;

  private renderer: THREE.WebGLRenderer;

  private composer: EffectComposer;

  private bloom: UnrealBloomPass;

  private roomGroup = new THREE.Group();

  private entityGroup = new THREE.Group();

  private pickGroup = new THREE.Group();

  private previewGroup = new THREE.Group();

  private placementMeshes: THREE.Mesh[] = [];

  private pickProxies: PickProxy[] = [];

  private roomKey = "";

  private lineMaterials: LineMaterial[] = [];

  private previewMaterials: LineMaterial[] = [];

  private roomLineMaterials: LineMaterial[] = [];

  private roomLabelTextures: THREE.Texture[] = [];

  private shadowTexture: THREE.Texture | null = null;

  private shadowPositions: number[] = [];

  private raycaster = new THREE.Raycaster();

  private pointerNdc = new THREE.Vector2();

  constructor(private canvas: HTMLCanvasElement, private getRoom: () => RoomModel) {
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));

    this.scene.background = new THREE.Color(BG_COLOR);
    this.scene.fog = new THREE.Fog(BG_COLOR, 18, 45);

    this.camera = new THREE.PerspectiveCamera(55, 1, 0.1, 200);
    this.camera.position.set(7, 6, 9);

    this.controls = new OrbitControls(this.camera, canvas);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;
    this.controls.minDistance = 1.5;
    this.controls.maxDistance = 60;
    this.controls.maxPolarAngle = Math.PI * 0.52;
    this.controls.target.set(0, 1.2, 0);

    this.scene.add(this.roomGroup, this.entityGroup, this.pickGroup, this.previewGroup);

    this.scene.add(new THREE.AmbientLight(0xffffff, 0.6));
    const key = new THREE.DirectionalLight(0xffffff, 0.6);
    key.position.set(5, 10, 7);
    this.scene.add(key);

    this.composer = new EffectComposer(this.renderer);
    this.composer.addPass(new RenderPass(this.scene, this.camera));

    this.bloom = new UnrealBloomPass(new THREE.Vector2(1, 1), 1.2, 0.7, 0.25);
    this.composer.addPass(this.bloom);
    this.composer.addPass(new OutputPass());

    window.addEventListener("resize", this.handleResize);
    this.handleResize();
    this.renderer.setAnimationLoop(this.animate);
  }

  dispose(): void {
    this.renderer.setAnimationLoop(null);
    window.removeEventListener("resize", this.handleResize);
    this.controls.dispose();
    this.disposeGroup(this.scene);
    this.renderer.dispose();
  }

  render(ctx: RenderContext): void {
    const { model } = ctx;
    this.rebuildRoom(model.room);

    this.disposeGroup(this.entityGroup);
    this.disposeGroup(this.pickGroup);
    this.pickProxies = [];
    this.lineMaterials = [];
    this.shadowPositions = [];

    this.buildStrips(model, ctx);
    this.buildObjects(model, ctx);
    this.buildSelection(model, ctx);
    this.buildFloorShadows();
    this.updateLineResolutions();
  }

  getPickTargets(): THREE.Object3D[] {
    return this.pickProxies.map((p) => p.object);
  }

  entityIdFor(target: THREE.Object3D | null): EntityId | null {
    for (let obj: THREE.Object3D | null = target; obj; obj = obj.parent) {
      const proxy = this.pickProxies.find((p) => p.object === obj);
      if (proxy) return proxy.id;
    }
    return null;
  }

  pointerToRoom(event: PointerEvent): Vec3 | null {
    const rect = this.canvas.getBoundingClientRect();
    this.pointerNdc.set(
      ((event.clientX - rect.left) / rect.width) * 2 - 1,
      -((event.clientY - rect.top) / rect.height) * 2 + 1,
    );
    this.raycaster.setFromCamera(this.pointerNdc, this.camera);
    const hits = this.raycaster.intersectObjects(this.placementMeshes, false);
    if (hits.length === 0) return null;
    const point = hits[0].point.clone();

    point.sub(this.roomGroup.position);
    const room = this.getRoom();
    return snapVec3(clampToRoom({ x: point.x, y: point.y, z: point.z }, room));
  }

  setPlacementPreview(points: Vec3[], cursor: Vec3 | null): void {
    this.disposeGroup(this.previewGroup);
    for (const material of this.previewMaterials) material.dispose();
    this.previewMaterials = [];
    const toWorld = (p: Vec3): THREE.Vector3 =>
      new THREE.Vector3(p.x, p.y, p.z).add(this.roomGroup.position);

    if (points.length > 0) {
      const positions: number[] = [];
      for (const p of points) positions.push(p.x, p.y, p.z);
      const geometry = new LineGeometry();
      geometry.setPositions(positions);
      const previewMaterial = new LineMaterial({
        color: SELECT_COLOR,
        linewidth: 2.5,
        dashed: false,
        transparent: true,
        opacity: 0.8,
      });
      this.previewMaterials.push(previewMaterial);
      const preview = new Line2(geometry, previewMaterial);
      preview.computeLineDistances();
      preview.position.copy(this.roomGroup.position);
      this.previewGroup.add(preview);

      for (const p of points) {
        const dot = new THREE.Mesh(
          new THREE.SphereGeometry(0.04, 12, 8),
          new THREE.MeshBasicMaterial({ color: SELECT_COLOR }),
        );
        dot.position.copy(toWorld(p));
        this.previewGroup.add(dot);
      }
    }

    if (cursor) {
      const dot = new THREE.Mesh(
        new THREE.SphereGeometry(0.05, 12, 8),
        new THREE.MeshBasicMaterial({ color: SELECT_COLOR }),
      );
      dot.position.copy(toWorld(cursor));
      this.previewGroup.add(dot);
    }

    this.updateLineResolutions();
  }

  private rebuildRoom(room: RoomModel): void {
    const key = `${room.width}x${room.depth}x${room.height}`;
    if (key === this.roomKey) return;
    this.roomKey = key;
    this.disposeGroup(this.roomGroup);
    for (const material of this.roomLineMaterials) material.dispose();
    this.roomLineMaterials = [];
    for (const texture of this.roomLabelTextures) texture.dispose();
    this.roomLabelTextures = [];
    this.placementMeshes = [];

    this.roomGroup.position.set(-room.width / 2, 0, -room.depth / 2);

    const boxGeometry = new THREE.BoxGeometry(room.width, room.height, room.depth);
    const edges = new THREE.EdgesGeometry(boxGeometry);
    boxGeometry.dispose();
    const edgePositions = edges.getAttribute("position");
    const outlinePositions: number[] = [];
    for (let i = 0; i < edgePositions.count; i++) {
      outlinePositions.push(edgePositions.getX(i), edgePositions.getY(i), edgePositions.getZ(i));
    }
    edges.dispose();
    const outlineGeometry = new LineGeometry();
    outlineGeometry.setPositions(outlinePositions);
    const outlineMaterial = new LineMaterial({
      color: WIRE_COLOR,
      linewidth: 2.5,
      transparent: true,
      opacity: 0.8,
    });
    this.roomLineMaterials.push(outlineMaterial);
    const outline = new LineSegments2(outlineGeometry, outlineMaterial);
    outline.computeLineDistances();
    outline.position.set(room.width / 2, room.height / 2, room.depth / 2);
    this.roomGroup.add(outline);

    const gridSize = Math.max(room.width, room.depth);
    const grid = new THREE.GridHelper(
      gridSize,
      Math.max(1, Math.round(gridSize)),
      GRID_COLOR,
      GRID_COLOR,
    );
    (grid.material as THREE.Material).transparent = true;
    (grid.material as THREE.Material).opacity = 0.8;
    grid.scale.set(room.width / gridSize, 1, room.depth / gridSize);
    grid.position.set(room.width / 2, 0, room.depth / 2);
    this.roomGroup.add(grid);

    this.addCornerLabels(room);

    const addSurface = (
      width: number,
      height: number,
      position: Vec3,
      rotation: THREE.Euler,
    ): void => {
      const mesh = new THREE.Mesh(
        new THREE.PlaneGeometry(width, height),
        new THREE.MeshBasicMaterial({
          color: FLOOR_COLOR,
          transparent: true,
          opacity: 0.05,
          side: THREE.DoubleSide,
          depthWrite: false,
        }),
      );
      mesh.position.set(position.x, position.y, position.z);
      mesh.rotation.copy(rotation);
      this.roomGroup.add(mesh);
      this.placementMeshes.push(mesh);
    };

    addSurface(room.width, room.depth, { x: room.width / 2, y: 0, z: room.depth / 2 },
      new THREE.Euler(-Math.PI / 2, 0, 0));
    addSurface(room.width, room.depth, { x: room.width / 2, y: room.height, z: room.depth / 2 },
      new THREE.Euler(Math.PI / 2, 0, 0));

    addSurface(room.width, room.height, { x: room.width / 2, y: room.height / 2, z: 0 },
      new THREE.Euler(0, 0, 0));
    addSurface(room.width, room.height, { x: room.width / 2, y: room.height / 2, z: room.depth },
      new THREE.Euler(Math.PI, 0, 0));
    addSurface(room.depth, room.height, { x: 0, y: room.height / 2, z: room.depth / 2 },
      new THREE.Euler(0, Math.PI / 2, 0));
    addSurface(room.depth, room.height, { x: room.width, y: room.height / 2, z: room.depth / 2 },
      new THREE.Euler(0, -Math.PI / 2, 0));

    this.controls.target.set(0, Math.min(1.4, room.height / 2), 0);
  }

  private addCornerLabels(room: RoomModel): void {
    const fmt = (value: number): string => String(Math.round(value * 10) / 10);
    const corners: Array<[number, number]> = [
      [0, 0],
      [room.width, 0],
      [0, room.depth],
      [room.width, room.depth],
    ];

    for (const [x, z] of corners) {
      const text = `${fmt(x)}, ${fmt(z)}`;
      const canvas = document.createElement("canvas");
      canvas.width = 256;
      canvas.height = 112;
      const context = canvas.getContext("2d");
      if (context) {

        context.font = "bold 46px monospace";
        context.textAlign = "center";
        context.textBaseline = "middle";

        context.fillStyle = "rgba(7, 9, 13, 0.85)";
        context.fillRect(0, 0, 256, 112);
        context.strokeStyle = "rgba(143, 163, 196, 0.35)";
        context.lineWidth = 3;
        context.strokeRect(2, 2, 252, 108);
        context.fillStyle = "#aebfda";
        context.fillText(text, 128, 58);
      }
      const texture = new THREE.CanvasTexture(canvas);
      texture.colorSpace = THREE.SRGBColorSpace;
      this.roomLabelTextures.push(texture);
      const sprite = new THREE.Sprite(
        new THREE.SpriteMaterial({
          map: texture,
          transparent: true,
          opacity: 0.95,
          depthTest: false,
          depthWrite: false,
        }),
      );
      sprite.scale.set(0.95, 0.42, 1);

      const insetX = x === 0 ? 0.35 : -0.35;
      const insetZ = z === 0 ? 0.35 : -0.35;
      sprite.position.set(x + insetX, 0.2, z + insetZ);
      sprite.renderOrder = 20;
      this.roomGroup.add(sprite);
    }
  }

  private buildStrips(model: SceneModel, ctx: RenderContext): void {
    if (model.strips.length === 0) return;

    const positions: number[] = [];
    const colors: number[] = [];

    const ledPositions: number[] = [];
    const ledColors: number[] = [];
    const tmpColor = new THREE.Color();

    for (const strip of model.strips) {
      const segmentColors = this.effectiveSegmentColors(strip, ctx);
      const pts = strip.points;
      for (let i = 0; i < pts.length - 1; i++) {
        positions.push(pts[i].x, pts[i].y, pts[i].z, pts[i + 1].x, pts[i + 1].y, pts[i + 1].z);
        const c = new THREE.Color(segmentColors[i]);
        colors.push(c.r, c.g, c.b, c.r, c.g, c.b);
      }

      const dots = this.samplePointsAlongPolyline(pts, strip.ledCount);
      for (let i = 0; i < dots.length; i++) {
        const segmentIndex = this.segmentIndexAt(strip, i / Math.max(1, dots.length - 1));
        const c = new THREE.Color(segmentColors[Math.min(segmentColors.length - 1, segmentIndex)]);

        const scale = this.brightnessScale(strip, ctx);
        tmpColor.setRGB(c.r * scale, c.g * scale, c.b * scale);
        ledPositions.push(dots[i].x, dots[i].y, dots[i].z);
        ledColors.push(tmpColor.r, tmpColor.g, tmpColor.b);
      }
      this.addPickProxyForPolyline(strip.id, pts);
      this.collectFloorShadow(pts);
    }

    if (positions.length > 0) {
      const geometry = new LineGeometry();
      geometry.setPositions(positions);
      geometry.setColors(colors);
      const strips = new LineSegments2(
        geometry,
        this.makeLineMaterial({
          vertexColors: true,
          worldUnits: false,
          linewidth: 3,
          transparent: true,
        }),
      );
      strips.computeLineDistances();
      strips.position.copy(this.roomGroup.position);
      this.entityGroup.add(strips);
    }

    if (ledPositions.length > 0) {
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute("position", new THREE.Float32BufferAttribute(ledPositions, 3));
      geometry.setAttribute("color", new THREE.Float32BufferAttribute(ledColors, 3));
      const leds = new THREE.Points(
        geometry,
        new THREE.PointsMaterial({
          vertexColors: true,
          size: 0.09,
          sizeAttenuation: true,
          transparent: true,
          opacity: 0.95,
          depthWrite: false,
        }),
      );
      leds.position.copy(this.roomGroup.position);
      this.entityGroup.add(leds);
    }
  }

  private buildObjects(model: SceneModel, ctx: RenderContext): void {

    const linePositions: number[] = [];
    const lineIds: { id: EntityId; start: number; count: number }[] = [];

    const boxPositions: number[] = [];

    const pointPositions: number[] = [];

    const selected = ctx.selectedId;

    for (const obj of model.objects) {
      if (obj.kind === "line") {
        const start = linePositions.length / 3;
        for (let i = 0; i < obj.points.length - 1; i++) {
          const a = obj.points[i];
          const b = obj.points[i + 1];
          linePositions.push(a.x, a.y, a.z, b.x, b.y, b.z);
        }
        lineIds.push({ id: obj.id, start, count: obj.points.length - 1 });
        this.addPickProxyForPolyline(obj.id, obj.points);
        this.collectFloorShadow(obj.points);
      } else if (obj.kind === "box") {
        const box = new THREE.BoxGeometry(obj.size.x, obj.size.y, obj.size.z);
        const edges = new THREE.EdgesGeometry(box);
        box.dispose();
        const pos = edges.getAttribute("position");
        for (let i = 0; i < pos.count; i++) {
          boxPositions.push(
            pos.getX(i) + obj.center.x,
            pos.getY(i) + obj.center.y,
            pos.getZ(i) + obj.center.z,
          );
        }
        edges.dispose();
        if (obj.id === selected) {

          const boxGeo = new THREE.BoxGeometry(obj.size.x, obj.size.y, obj.size.z);
          const edgeGeo = new THREE.EdgesGeometry(boxGeo);
          boxGeo.dispose();
          const highlight = new THREE.LineSegments(
            edgeGeo,
            new THREE.LineBasicMaterial({ color: SELECT_COLOR }),
          );
          highlight.position.set(obj.center.x, obj.center.y, obj.center.z);
          highlight.position.add(this.roomGroup.position);
          this.entityGroup.add(highlight);
        }

        const proxy = new THREE.Mesh(
          new THREE.BoxGeometry(obj.size.x, obj.size.y, obj.size.z),
          new THREE.MeshBasicMaterial({ transparent: true, opacity: 0, depthWrite: false }),
        );
        proxy.position.set(obj.center.x, obj.center.y, obj.center.z);
        proxy.position.add(this.roomGroup.position);
        this.pickGroup.add(proxy);
        this.pickProxies.push({ id: obj.id, object: proxy });

        this.addContactShadow(obj.center.x, obj.center.z, Math.max(obj.size.x, obj.size.z) * 1.6);
      } else {
        pointPositions.push(obj.position.x, obj.position.y, obj.position.z);
        const proxy = new THREE.Mesh(
          new THREE.SphereGeometry(0.12, 10, 8),
          new THREE.MeshBasicMaterial({ transparent: true, opacity: 0, depthWrite: false }),
        );
        proxy.position.set(obj.position.x, obj.position.y, obj.position.z);
        proxy.position.add(this.roomGroup.position);
        this.pickGroup.add(proxy);
        this.pickProxies.push({ id: obj.id, object: proxy });

        this.addContactShadow(obj.position.x, obj.position.z, 0.35);
      }
    }

    if (linePositions.length > 0) {
      const geometry = new LineGeometry();
      geometry.setPositions(linePositions);
      const lines = new LineSegments2(
        geometry,
        this.makeLineMaterial({
          color: LINE_COLOR,
          linewidth: 1.5,
          transparent: true,
          opacity: 0.9,
        }),
      );
      lines.computeLineDistances();
      lines.position.copy(this.roomGroup.position);
      this.entityGroup.add(lines);
    }

    if (boxPositions.length > 0) {
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute("position", new THREE.Float32BufferAttribute(boxPositions, 3));
      const boxes = new THREE.LineSegments(
        geometry,
        new THREE.LineBasicMaterial({ color: WIRE_COLOR, transparent: true, opacity: 0.95 }),
      );
      boxes.position.copy(this.roomGroup.position);
      this.entityGroup.add(boxes);
    }

    if (pointPositions.length > 0) {
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute("position", new THREE.Float32BufferAttribute(pointPositions, 3));
      const points = new THREE.Points(
        geometry,
        new THREE.PointsMaterial({
          color: POINT_COLOR,
          size: 0.11,
          sizeAttenuation: true,
          transparent: true,
          opacity: 0.95,
          depthWrite: false,
        }),
      );
      points.position.copy(this.roomGroup.position);
      this.entityGroup.add(points);
    }

    void lineIds;
  }

  private buildSelection(model: SceneModel, ctx: RenderContext): void {
    const id = ctx.selectedId;
    if (!id) return;
    const strip = model.strips.find((s) => s.id === id);
    if (strip && strip.points.length >= 2) {
      const positions: number[] = [];
      for (const p of strip.points) positions.push(p.x, p.y, p.z);
      const geometry = new LineGeometry();
      geometry.setPositions(positions);
      const highlight = new Line2(
        geometry,
        this.makeLineMaterial({
          color: SELECT_COLOR,
          linewidth: 5,
          transparent: true,
          opacity: 0.65,
        }),
      );
      highlight.computeLineDistances();
      highlight.position.copy(this.roomGroup.position);
      this.entityGroup.add(highlight);
      return;
    }
    const line = model.objects.find((o) => o.id === id && o.kind === "line");
    if (line && line.kind === "line" && line.points.length >= 2) {
      const positions: number[] = [];
      for (const p of line.points) positions.push(p.x, p.y, p.z);
      const geometry = new LineGeometry();
      geometry.setPositions(positions);
      const highlight = new Line2(
        geometry,
        this.makeLineMaterial({ color: SELECT_COLOR, linewidth: 3.5, transparent: true, opacity: 0.9 }),
      );
      highlight.computeLineDistances();
      highlight.position.copy(this.roomGroup.position);
      this.entityGroup.add(highlight);
    }
  }

  private effectiveSegmentColors(strip: StripModel, ctx: RenderContext): string[] {
    const live = strip.deviceId ? ctx.stateById.get(strip.deviceId) ?? null : null;
    const liveHex = this.liveColorHex(live);
    const count = Math.max(0, strip.points.length - 1);
    const result: string[] = [];
    for (let i = 0; i < count; i++) {
      const explicit = strip.segmentColors[i] ?? null;
      result.push(explicit ?? liveHex ?? STRIP_DEFAULT_COLOR);
    }
    return result;
  }

  private brightnessScale(strip: StripModel, ctx: RenderContext): number {
    if (!strip.deviceId) return 1;
    const live = ctx.stateById.get(strip.deviceId);
    if (!live || !live.on) return 0.25;
    return 0.35 + 0.65 * (live.brightness / 255);
  }

  private liveColorHex(state: DeviceState | null): string | null {
    if (!state || !state.on) return state ? STRIP_OFF_COLOR : null;
    if (!state.color) return STRIP_DEFAULT_COLOR;
    const [r, g, b] = state.color;
    const hex = (v: number) => v.toString(16).padStart(2, "0");
    return `#${hex(r)}${hex(g)}${hex(b)}`;
  }

  private samplePointsAlongPolyline(points: Vec3[], count: number): Vec3[] {
    if (points.length < 2 || count <= 0) return [];
    const segments: { a: Vec3; b: Vec3; len: number }[] = [];
    let total = 0;
    for (let i = 0; i < points.length - 1; i++) {
      const a = points[i];
      const b = points[i + 1];
      const len = Math.hypot(b.x - a.x, b.y - a.y, b.z - a.z);
      segments.push({ a, b, len });
      total += len;
    }
    if (total === 0) return [points[0]];
    const result: Vec3[] = [];
    for (let i = 0; i < count; i++) {
      const target = (i / count) * total;
      let travelled = 0;
      for (const seg of segments) {
        if (target <= travelled + seg.len || seg === segments[segments.length - 1]) {
          const t = seg.len === 0 ? 0 : (target - travelled) / seg.len;
          result.push({
            x: seg.a.x + (seg.b.x - seg.a.x) * t,
            y: seg.a.y + (seg.b.y - seg.a.y) * t,
            z: seg.a.z + (seg.b.z - seg.a.z) * t,
          });
          break;
        }
        travelled += seg.len;
      }
    }
    return result;
  }

  private segmentIndexAt(strip: StripModel, fraction: number): number {
    const count = Math.max(1, strip.points.length - 1);
    return Math.min(count - 1, Math.floor(fraction * count));
  }

  private addPickProxyForPolyline(id: EntityId, points: Vec3[]): void {
    if (points.length < 2) return;
    const positions: number[] = [];
    for (let i = 0; i < points.length - 1; i++) {
      const a = points[i];
      const b = points[i + 1];
      positions.push(a.x, a.y, a.z, b.x, b.y, b.z);
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
    const proxy = new THREE.Line(
      geometry,
      new THREE.LineBasicMaterial({ transparent: true, opacity: 0, depthWrite: false }),
    );
    proxy.position.copy(this.roomGroup.position);
    proxy.userData.entityId = id;
    this.pickGroup.add(proxy);
    this.pickProxies.push({ id, object: proxy });
  }

  private makeLineMaterial(params: ConstructorParameters<typeof LineMaterial>[0]): LineMaterial {
    const material = new LineMaterial(params);
    this.lineMaterials.push(material);
    return material;
  }

  private collectFloorShadow(points: Vec3[]): void {
    for (let i = 0; i < points.length - 1; i++) {
      const a = points[i];
      const b = points[i + 1];
      if (a.y > 0.1 && b.y > 0.1) {
        this.shadowPositions.push(a.x, 0.003, a.z, b.x, 0.003, b.z);
      }
    }
  }

  private addContactShadow(x: number, z: number, size: number): void {
    const shadow = new THREE.Mesh(
      new THREE.PlaneGeometry(size, size),
      new THREE.MeshBasicMaterial({
        map: this.getShadowTexture(),
        color: 0x000000,
        transparent: true,
        opacity: 0.5,
        depthWrite: false,
      }),
    );
    shadow.rotation.x = -Math.PI / 2;
    shadow.position.set(x, 0.004, z);
    shadow.position.add(this.roomGroup.position);
    shadow.renderOrder = 1;
    this.entityGroup.add(shadow);
  }

  private buildFloorShadows(): void {
    if (this.shadowPositions.length === 0) return;
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute("position", new THREE.Float32BufferAttribute(this.shadowPositions, 3));
    const shadows = new THREE.LineSegments(
      geometry,
      new THREE.LineBasicMaterial({
        color: 0x000000,
        transparent: true,
        opacity: 0.35,
        depthWrite: false,
      }),
    );
    shadows.position.copy(this.roomGroup.position);
    shadows.renderOrder = 1;
    this.entityGroup.add(shadows);
  }

  private getShadowTexture(): THREE.Texture {
    if (this.shadowTexture) return this.shadowTexture;
    const canvas = document.createElement("canvas");
    canvas.width = 128;
    canvas.height = 128;
    const context = canvas.getContext("2d");
    if (context) {
      const gradient = context.createRadialGradient(64, 64, 8, 64, 64, 64);
      gradient.addColorStop(0, "rgba(0, 0, 0, 0.9)");
      gradient.addColorStop(0.6, "rgba(0, 0, 0, 0.35)");
      gradient.addColorStop(1, "rgba(0, 0, 0, 0)");
      context.fillStyle = gradient;
      context.fillRect(0, 0, 128, 128);
    }
    this.shadowTexture = new THREE.CanvasTexture(canvas);
    return this.shadowTexture;
  }

  private updateLineResolutions(): void {
    const size = this.renderer.getSize(new THREE.Vector2());
    for (const material of [
      ...this.lineMaterials,
      ...this.previewMaterials,
      ...this.roomLineMaterials,
    ]) {
      material.resolution.set(size.x, size.y);
    }
  }

  private disposeGroup(group: THREE.Object3D): void {    for (const child of [...group.children]) {
      group.remove(child);
      child.traverse((obj) => {
        const mesh = obj as THREE.Mesh & { geometry?: THREE.BufferGeometry };
        mesh.geometry?.dispose?.();
        const material = (obj as THREE.Mesh).material;
        if (Array.isArray(material)) {
          material.forEach((m) => m.dispose());
        } else if (material) {
          (material as THREE.Material).dispose();
        }
      });
    }
  }

  private handleResize = (): void => {
    const rect = this.canvas.getBoundingClientRect();
    const width = Math.max(1, rect.width);
    const height = Math.max(1, rect.height);
    this.renderer.setSize(width, height, false);
    this.composer.setSize(width, height);
    this.bloom.setSize(width, height);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
  };

  private animate = (): void => {
    this.controls.update();
    this.composer.render();
  };
}
