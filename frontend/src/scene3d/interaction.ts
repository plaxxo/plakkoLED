import * as THREE from "three";

import { SceneRenderer } from "./renderer";
import { SceneStore } from "./store";
import { Vec3, addBox, addLine, addPoint, addStrip, moveEntity, removeEntity } from "./model";

export type Tool = "select" | "strip" | "line" | "box" | "point";

export interface InteractionCallbacks {
  onHint(text: string): void;

  onToolChanged?(tool: Tool): void;
}


const TOOL_SHORTCUTS: Record<string, Tool> = {
  a: "select",
  s: "strip",
  l: "line",
  b: "box",
  p: "point",
};

const HINTS: Record<Tool, string> = {
  select:
    "Klicken: Auswahl \u00b7 Ziehen: Objekt verschieben \u00b7 Entf: l\u00f6schen \u00b7 Esc: Auswahl aufheben",
  strip:
    "Klick: Punkt setzen \u00b7 Doppelklick / Enter / Klick auf Startpunkt: fertig \u00b7 Esc: abbrechen \u00b7 Snap: 5 cm",
  line: "Klick: Punkt setzen \u00b7 Doppelklick / Enter: fertig \u00b7 Esc: abbrechen",
  box: "Klick auf Boden/Wand: Box platzieren",
  point: "Klick auf Boden/Wand: Punkt platzieren",
};


const FINISH_RADIUS = 0.15;

const CLICK_TOLERANCE = 6;

export class InteractionManager {
  private tool: Tool = "select";

  private pendingPoints: Vec3[] = [];

  private pointerDownScreen: { x: number; y: number } | null = null;

  private drag: { id: string; last: Vec3 } | null = null;

  private raycaster = new THREE.Raycaster();

  constructor(
    private canvas: HTMLCanvasElement,
    private renderer: SceneRenderer,
    private store: SceneStore,
    private callbacks: InteractionCallbacks,
  ) {
    this.raycaster.params.Line = { threshold: 0.12 };

    canvas.addEventListener("pointerdown", this.onPointerDown);
    canvas.addEventListener("pointermove", this.onPointerMove);
    canvas.addEventListener("pointerup", this.onPointerUp);
    canvas.addEventListener("dblclick", this.onDoubleClick);
    window.addEventListener("keydown", this.onKeyDown);
  }

  dispose(): void {
    this.canvas.removeEventListener("pointerdown", this.onPointerDown);
    this.canvas.removeEventListener("pointermove", this.onPointerMove);
    this.canvas.removeEventListener("pointerup", this.onPointerUp);
    this.canvas.removeEventListener("dblclick", this.onDoubleClick);
    window.removeEventListener("keydown", this.onKeyDown);
  }

  getTool(): Tool {
    return this.tool;
  }

  setTool(tool: Tool): void {
    this.cancelPlacement();
    this.tool = tool;
    this.callbacks.onHint(HINTS[tool]);
    this.callbacks.onToolChanged?.(tool);
  }

  hasPendingPlacement(): boolean {
    return this.pendingPoints.length > 0;
  }

  cancelPlacement(): void {
    this.pendingPoints = [];
    this.renderer.setPlacementPreview([], null);
  }

  finishPlacement(): void {
    const points = this.pendingPoints;
    this.cancelPlacement();
    if (points.length < 2) return;

    if (this.tool === "strip") {
      const ledCount = 30;
      const { model, stripId } = addStrip(this.store.getModel(), points, ledCount);
      this.store.applyOp(() => model, stripId);
    } else if (this.tool === "line") {
      const { model, id } = addLine(this.store.getModel(), points);
      this.store.applyOp(() => model, id);
    }
  }

  private onPointerDown = (event: PointerEvent): void => {
    if (event.button !== 0) return;
    this.pointerDownScreen = { x: event.clientX, y: event.clientY };

    if (this.tool === "select") {
      const id = this.pickEntity(event);
      if (id) {
        const room = this.renderer.pointerToRoom(event);
        if (room) {
          this.drag = { id, last: room };
          this.store.select(id);
          this.canvas.setPointerCapture(event.pointerId);
          return;
        }
      }
    }
  };

  private onPointerMove = (event: PointerEvent): void => {
    if (this.drag) {
      const room = this.renderer.pointerToRoom(event);
      if (!room) return;
      const delta = {
        x: room.x - this.drag.last.x,
        y: room.y - this.drag.last.y,
        z: room.z - this.drag.last.z,
      };
      if (delta.x === 0 && delta.y === 0 && delta.z === 0) return;
      const id = this.drag.id;
      this.store.applyOp((model) => moveEntity(model, id, delta));
      this.drag.last = room;
      return;
    }

    if (this.tool === "strip" || this.tool === "line") {
      const room = this.renderer.pointerToRoom(event);
      this.renderer.setPlacementPreview(this.pendingPoints, room);
    }
  };

  private onPointerUp = (event: PointerEvent): void => {
    if (this.drag) {
      this.drag = null;
      try {
        this.canvas.releasePointerCapture(event.pointerId);
      } catch {

      }
      this.pointerDownScreen = null;
      return;
    }

    const down = this.pointerDownScreen;
    this.pointerDownScreen = null;
    if (!down) return;
    const moved = Math.hypot(event.clientX - down.x, event.clientY - down.y);
    if (moved > CLICK_TOLERANCE) return;

    const room = this.renderer.pointerToRoom(event);
    if (!room) return;

    switch (this.tool) {
      case "select": {
        const id = this.pickEntity(event);
        this.store.select(id);
        break;
      }
      case "strip":
      case "line": {
        if (this.pendingPoints.length > 0) {
          const first = this.pendingPoints[0];
          const dist = Math.hypot(
            room.x - first.x,
            room.y - first.y,
            room.z - first.z,
          );
          if (dist <= FINISH_RADIUS) {
            this.finishPlacement();
            return;
          }
        }
        this.pendingPoints.push(room);
        this.renderer.setPlacementPreview(this.pendingPoints, room);
        break;
      }
      case "box": {
        const { model, id } = addBox(this.store.getModel(), room);
        this.store.applyOp(() => model, id);
        break;
      }
      case "point": {
        const { model, id } = addPoint(this.store.getModel(), room);
        this.store.applyOp(() => model, id);
        break;
      }
    }
  };

  private onDoubleClick = (): void => {
    if (this.tool === "strip" || this.tool === "line") {
      this.finishPlacement();
    }
  };

  private onKeyDown = (event: KeyboardEvent): void => {
    const target = event.target as HTMLElement | null;
    if (target && (target.tagName === "INPUT" || target.tagName === "SELECT" || target.tagName === "TEXTAREA")) {
      return;
    }

    switch (event.key) {
      case "Enter":
        if (this.tool === "strip" || this.tool === "line") this.finishPlacement();
        break;
      case "Escape":
        if (this.hasPendingPlacement()) {
          this.cancelPlacement();
        } else {
          this.store.select(null);
        }
        break;
      case "Delete":
      case "Backspace": {
        const id = this.store.getSelectedId();
        if (id) {
          this.store.applyOp((model) => removeEntity(model, id), null);
        }
        break;
      }
      default: {

        if (event.ctrlKey || event.metaKey || event.altKey) break;
        const tool = TOOL_SHORTCUTS[event.key.toLowerCase()];
        if (tool) this.setTool(tool);
        break;
      }
    }
  };

  private pickEntity(event: PointerEvent): string | null {
    const rect = this.canvas.getBoundingClientRect();
    const ndc = new THREE.Vector2(
      ((event.clientX - rect.left) / rect.width) * 2 - 1,
      -((event.clientY - rect.top) / rect.height) * 2 + 1,
    );
    this.raycaster.setFromCamera(ndc, this.renderer.camera);
    const hits = this.raycaster.intersectObjects(this.renderer.getPickTargets(), false);
    if (hits.length === 0) return null;
    return this.renderer.entityIdFor(hits[0].object);
  }
}
