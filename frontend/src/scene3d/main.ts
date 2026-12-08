import { SceneRenderer } from "./renderer";
import { SceneStore, StoreState } from "./store";
import { InteractionManager, Tool } from "./interaction";
import { Vec3, patchStrip, removeEntity, setSegmentColor, withRoom } from "./model";
import {
  DeviceState,
  DeviceSummary,
  getDeviceState,
  listDevices,
  loadScene,
  saveScene,
  setDeviceState,
} from "./api";

const POLL_INTERVAL_MS = 5000;

function requireElement<T extends HTMLElement>(selector: string): T {
  const el = document.querySelector<T>(selector);
  if (!el) throw new Error(`Element fehlt: ${selector}`);
  return el;
}


function h(tag: string, attrs: Record<string, string | ((e: Event) => void)> = {}): HTMLElement {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (typeof value === "function") {
      el.addEventListener(key.replace(/^on/, ""), value as EventListener);
    } else if (key === "class") {
      el.className = value;
    } else if (key === "text") {
      el.textContent = value;
    } else {
      el.setAttribute(key, value);
    }
  }
  return el;
}

function label(text: string): HTMLElement {
  return h("span", { class: "text-xs text-secondary block", text });
}

class Scene3DApp {
  private store = new SceneStore();

  private renderer!: SceneRenderer;

  private interaction!: InteractionManager;

  private devices: DeviceSummary[] = [];

  private stateById = new Map<string, DeviceState | null>();

  private inspector: HTMLElement;

  private status: HTMLElement;

  private saveButton: HTMLButtonElement;

  private dirtyIndicator: HTMLElement;

  private deleteButton: HTMLButtonElement;

  private toolButtons: HTMLElement[] = [];

  private hint: HTMLElement;

  private settingsToggle: HTMLElement;

  private settingsPanel: HTMLElement;

  private settingsBody: HTMLElement;

  private inspectorToggle: HTMLElement;

  private inspectorPanel: HTMLElement;

  private saveIcon: HTMLElement;

  private saveLabel: HTMLElement;

  private settingsOpen = false;

  private inspectorOpen = true;

  private saving = false;

  private pollTimer: number | null = null;

  constructor() {
    this.inspector = requireElement("#scene3d-inspector");
    this.status = requireElement("#scene3d-status");
    this.saveButton = requireElement<HTMLButtonElement>("#scene3d-save");
    this.saveIcon = requireElement("#scene3d-save-icon");
    this.saveLabel = requireElement("#scene3d-save-label");
    this.dirtyIndicator = requireElement("#scene3d-dirty");
    this.deleteButton = requireElement<HTMLButtonElement>("#scene3d-delete");
    this.hint = requireElement("#scene3d-hint");
    this.settingsToggle = requireElement("#scene3d-settings-toggle");
    this.settingsPanel = requireElement("#scene3d-settings");
    this.settingsBody = requireElement("#scene3d-settings-body");
    this.inspectorToggle = requireElement("#scene3d-inspector-toggle");
    this.inspectorPanel = requireElement("#scene3d-inspector-panel");
  }

  async start(): Promise<void> {
    const canvas = requireElement<HTMLCanvasElement>("#scene3d-canvas");
    this.renderer = new SceneRenderer(canvas, () => this.store.getModel().room);
    this.interaction = new InteractionManager(canvas, this.renderer, this.store, {
      onHint: (text) => this.setHint(text),
      onToolChanged: () => this.syncToolButtons(),
    });

    this.store.subscribe((state) => this.onStoreChange(state));

    this.wireToolbar();
    this.wireSaveButton();
    this.wireSettingsToggle();
    this.wireInspectorToggle();

    this.setStatus("Lade Szene...");
    try {
      const [scene, devices] = await Promise.all([loadScene(), listDevices()]);
      this.devices = devices;
      this.store.setModel(scene);
      this.setStatus("");
    } catch (error) {
      this.setStatus(`Fehler: ${(error as Error).message}`);
      return;
    }

    await this.pollStates();
    this.pollTimer = window.setInterval(() => {
      void this.pollStates();
    }, POLL_INTERVAL_MS);
  }

  stop(): void {
    if (this.pollTimer !== null) window.clearInterval(this.pollTimer);
    this.interaction.dispose();
    this.renderer.dispose();
  }

  private wireToolbar(): void {
    document.querySelectorAll<HTMLElement>(".scene3d-tool-btn").forEach((btn) => {
      this.toolButtons.push(btn);
      btn.addEventListener("click", () => {
        const tool = btn.dataset.tool as Tool;
        this.interaction.setTool(tool);
        this.syncToolButtons();
      });
    });
    this.deleteButton.addEventListener("click", () => {
      const id = this.store.getSelectedId();
      if (!id) return;
      this.store.applyOp((model) => removeEntity(model, id), null);
    });
    this.syncToolButtons();
  }

  private wireSaveButton(): void {
    this.saveButton.addEventListener("click", () => {
      void this.save();
    });
  }

  private async save(): Promise<void> {
    if (this.saving) return;
    this.saving = true;
    this.saveButton.disabled = true;
    this.setSaveState("saving");
    try {
      await saveScene(this.store.getModel());
      this.store.markSaved();
      this.setSaveState("saved");
      this.setStatus("Gespeichert");
      window.setTimeout(() => this.setStatus(""), 2000);
    } catch (error) {
      this.setSaveState("error");
      this.setStatus(`Fehler: ${(error as Error).message}`);
    } finally {
      this.saving = false;
      this.saveButton.disabled = false;
      window.setTimeout(() => this.setSaveState("idle"), 2200);
    }
  }

  private setSaveState(state: "idle" | "saving" | "saved" | "error"): void {
    this.saveIcon.textContent = "";
    this.saveIcon.classList.remove("loading", "text-success", "text-error");
    this.saveButton.classList.remove("btn-success", "btn-error");

    if (state === "saving") {
      this.saveIcon.classList.add("loading", "loading-xs");
      this.saveLabel.textContent = "Speichere...";
    } else if (state === "saved") {
      this.saveButton.classList.add("btn-success");
      this.saveIcon.innerHTML =
        '<svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="3" d="M5 13l4 4L19 7"></path></svg>';
      this.saveLabel.textContent = "Gespeichert";
    } else if (state === "error") {
      this.saveButton.classList.add("btn-error");
      this.saveLabel.textContent = "Fehler";
    } else {
      this.saveLabel.textContent = "Speichern";
    }
  }

  private wireSettingsToggle(): void {
    this.settingsToggle.addEventListener("click", () => {
      this.settingsOpen = !this.settingsOpen;
      this.settingsPanel.classList.toggle("hidden", !this.settingsOpen);
      this.settingsToggle.classList.toggle("open", this.settingsOpen);
    });
  }

  private wireInspectorToggle(): void {
    this.inspectorToggle.addEventListener("click", () => {
      this.inspectorOpen = !this.inspectorOpen;
      this.inspectorPanel.classList.toggle("hidden", !this.inspectorOpen);
      this.inspectorToggle.classList.toggle("open", this.inspectorOpen);
    });
  }

  private syncToolButtons(): void {
    for (const btn of this.toolButtons) {
      btn.classList.toggle("active", btn.dataset.tool === this.interaction.getTool());
    }
  }

  private setHint(text: string): void {
    this.hint.textContent = text;
    const bar = this.hint.parentElement;
    if (bar) bar.classList.toggle("hidden", text === "");
  }

  private setStatus(text: string): void {
    this.status.textContent = text;
  }

  private onStoreChange(state: StoreState): void {
    this.renderer.render({
      model: state.model,
      selectedId: state.selectedId,
      stateById: this.stateById,
    });
    this.dirtyIndicator.classList.toggle("hidden", !this.store.isDirty());
    this.deleteButton.disabled = state.selectedId === null;
    this.renderInspector(state);
    this.renderSettings(state);
  }

  private renderInspector(state: StoreState): void {
    const root = this.inspector;
    root.textContent = "";

    const id = state.selectedId;
    if (!id) {
      root.appendChild(this.buildEmptyState());
      return;
    }

    const strip = state.model.strips.find((s) => s.id === id);
    if (strip) {
      root.appendChild(this.buildStripSection(strip));
      return;
    }
    const obj = state.model.objects.find((o) => o.id === id);
    if (obj) {
      root.appendChild(this.buildObjectSection(obj));
    }
  }

  private renderSettings(state: StoreState): void {
    this.settingsBody.textContent = "";
    this.settingsBody.appendChild(this.buildRoomSection(state));
  }

  private buildEmptyState(): HTMLElement {
    const wrap = h("div", { class: "text-center py-10" });
    const icon = h("span", {
      class: "inline-flex w-12 h-12 items-center justify-center rounded-field bg-base-200 border border-base-300 text-secondary mb-3",
    });
    icon.innerHTML =
      '<svg class="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M15 15l-1.9-1.9M20 20l-3.5-3.5M4 4l7 16 2.5-6.5L20 11 4 4z"></path></svg>';
    wrap.appendChild(icon);
    wrap.appendChild(
      h("p", { class: "text-sm font-medium text-base-content", text: "Kein Objekt ausgew\u00e4hlt" }),
    );
    wrap.appendChild(
      h("p", {
        class: "text-xs text-secondary mt-1 leading-relaxed",
        text: "Klicke ein Objekt an, um es zu bearbeiten \u2014 oder w\u00e4hle links ein Werkzeug, um zu platzieren.",
      }),
    );
    return wrap;
  }

  private buildRoomSection(state: StoreState): HTMLElement {
    const { room } = state.model;
    const content = h("div", { class: "space-y-2" });

    const field = (text: string, value: number, key: "width" | "depth" | "height"): HTMLElement => {
      const input = h("input", {
        class: "input input-xs input-bordered rounded-field w-20 font-numeric bg-base-200",
        type: "number",
        min: "1",
        max: key === "height" ? "10" : "50",
        step: "0.1",
        value: String(value),
      }) as HTMLInputElement;
      input.addEventListener("change", () => {
        const parsed = Number.parseFloat(input.value);
        if (!Number.isFinite(parsed)) return;
        this.store.applyOp((model) =>
          withRoom(model, { ...model.room, [key]: parsed }),
        );
      });
      const row = h("label", { class: "flex items-center justify-between gap-2" });
      row.appendChild(label(text));
      row.appendChild(input);
      return row;
    };

    content.appendChild(field("Breite (m)", room.width, "width"));
    content.appendChild(field("Tiefe (m)", room.depth, "depth"));
    content.appendChild(field("H\u00f6he (m)", room.height, "height"));
    return content;
  }

  private buildStripSection(strip: {
    id: string;
    name: string;
    deviceId: string | null;
    ledCount: number;
    points: Vec3[];
    segmentColors: (string | null)[];
  }): HTMLElement {
    const section = h("div", { class: "space-y-2 mt-2" });
    section.appendChild(h("h2", { class: "text-sm font-heading font-semibold", text: "LED-Stripe" }));

    const nameInput = h("input", {
      class: "input input-xs input-bordered rounded-field w-full bg-base-200",
      type: "text",
      value: strip.name,
    }) as HTMLInputElement;
    nameInput.addEventListener("change", () => {
      this.store.applyOp((model) =>
        patchStrip(model, strip.id, { name: nameInput.value || strip.name }),
      );
    });
    const nameRow = h("label", { class: "block" });
    nameRow.appendChild(label("Name"));
    nameRow.appendChild(nameInput);
    section.appendChild(nameRow);

    const select = h("select", {
      class: "select select-xs select-bordered rounded-field w-full bg-base-200",
    }) as HTMLSelectElement;
    select.appendChild(h("option", { value: "", text: "\u2013 kein Ger\u00e4t \u2013" }));
    for (const device of this.devices) {
      const option = h("option", {
        value: device.id,
        text: `${device.name}${device.is_online ? "" : " (offline)"}`,
      }) as HTMLOptionElement;
      if (strip.deviceId === device.id) option.selected = true;
      select.appendChild(option);
    }
    select.addEventListener("change", () => {
      const deviceId = select.value || null;
      this.store.applyOp((model) => patchStrip(model, strip.id, { deviceId }));
      void this.pollStates();
    });
    const deviceRow = h("label", { class: "block" });
    deviceRow.appendChild(label("WLED-Ger\u00e4t"));
    deviceRow.appendChild(select);
    section.appendChild(deviceRow);

    const ledInput = h("input", {
      class: "input input-xs input-bordered rounded-field w-20 font-numeric bg-base-200",
      type: "number",
      min: "1",
      max: "1000",
      value: String(strip.ledCount),
    }) as HTMLInputElement;
    ledInput.addEventListener("change", () => {
      const parsed = Number.parseInt(ledInput.value, 10);
      if (!Number.isFinite(parsed)) return;
      this.store.applyOp((model) => patchStrip(model, strip.id, { ledCount: parsed }));
    });
    const ledRow = h("label", { class: "flex items-center justify-between gap-2" });
    ledRow.appendChild(label("LEDs"));
    ledRow.appendChild(ledInput);
    section.appendChild(ledRow);

    const segments = h("div", { class: "space-y-1" });
    segments.appendChild(label(`Segmente (${Math.max(0, strip.points.length - 1)})`));
    for (let i = 0; i < strip.points.length - 1; i++) {
      const colorInput = h("input", {
        class: "w-8 h-6 rounded cursor-pointer bg-transparent",
        type: "color",
        value: strip.segmentColors[i] ?? "#ffd9a0",
      }) as HTMLInputElement;
      const reset = h("button", {
        class: "btn btn-ghost btn-xs text-secondary",
        text: strip.segmentColors[i] ? "Ger\u00e4t" : "auto",
        title: "Farbe vom Ger\u00e4tezustand \u00fcbernehmen",
      });
      const index = i;
      colorInput.addEventListener("change", () => {
        this.store.applyOp((model) =>
          setSegmentColor(model, strip.id, index, colorInput.value),
        );
      });
      reset.addEventListener("click", () => {
        this.store.applyOp((model) => setSegmentColor(model, strip.id, index, null));
      });
      const row = h("div", { class: "flex items-center justify-between gap-2" });
      row.appendChild(label(`Seg. ${i + 1}`));
      const controls = h("div", { class: "flex items-center gap-1" });
      controls.appendChild(colorInput);
      controls.appendChild(reset);
      row.appendChild(controls);
      segments.appendChild(row);
    }
    section.appendChild(segments);

    if (strip.deviceId) {
      section.appendChild(this.buildDeviceControls(strip.deviceId));
    }

    return section;
  }

  private buildDeviceControls(deviceId: string): HTMLElement {
    const wrap = h("div", { class: "space-y-2 mt-2" });
    wrap.appendChild(
      h("div", { class: "border-t border-base-300/30 my-2" }),
    );
    wrap.appendChild(label("Ger\u00e4t steuern (live)"));

    const device = this.devices.find((d) => d.id === deviceId);
    const state = this.stateById.get(deviceId) ?? null;

    const toggle = h("button", {
      class: state?.on
        ? "btn btn-accent btn-xs rounded-field"
        : "btn btn-ghost btn-xs rounded-field",
      text: state ? (state.on ? "AN" : "AUS") : "Unbekannt",
    });
    toggle.addEventListener("click", () => {
      void (async () => {
        try {
          await setDeviceState(deviceId, { on: !(state?.on ?? false) });
          await this.pollStates();
        } catch (error) {
          this.setStatus(`Fehler: ${(error as Error).message}`);
        }
      })();
    });

    const brightness = h("input", {
      class: "range range-xs range-primary w-24",
      type: "range",
      min: "0",
      max: "255",
      value: String(state?.brightness ?? 128),
    }) as HTMLInputElement;
    brightness.addEventListener("change", () => {
      void (async () => {
        try {
          await setDeviceState(deviceId, {
            on: true,
            brightness: Number.parseInt(brightness.value, 10),
          });
          await this.pollStates();
        } catch (error) {
          this.setStatus(`Fehler: ${(error as Error).message}`);
        }
      })();
    });

    const row = h("div", { class: "flex items-center gap-2" });
    row.appendChild(toggle);
    row.appendChild(brightness);
    wrap.appendChild(row);
    wrap.appendChild(
      label(
        device
          ? `${device.name} \u00b7 ${device.ip_address}${state?.effect ? ` \u00b7 Effekt: ${state.effect}` : ""}`
          : deviceId,
      ),
    );
    return wrap;
  }

  private buildObjectSection(obj: {
    id: string;
    name: string;
    kind: "line" | "box" | "point";
  }): HTMLElement {
    const section = h("div", { class: "space-y-2 mt-2" });
    const kindLabel = { line: "Linie", box: "Box", point: "Punkt" }[obj.kind];
    section.appendChild(
      h("h2", { class: "text-sm font-heading font-semibold", text: kindLabel }),
    );
    section.appendChild(label(obj.name));

    const remove = h("button", {
      class: "btn btn-ghost btn-xs rounded-field text-error w-full",
      text: "Objekt l\u00f6schen",
    });
    remove.addEventListener("click", () => {
      this.store.applyOp((model) => removeEntity(model, obj.id), null);
    });
    section.appendChild(remove);
    return section;
  }

  private async pollStates(): Promise<void> {
    const deviceIds = new Set<string>();
    for (const strip of this.store.getModel().strips) {
      if (strip.deviceId) deviceIds.add(strip.deviceId);
    }

    await Promise.all(
      [...deviceIds].map(async (deviceId) => {
        this.stateById.set(deviceId, await getDeviceState(deviceId));
      }),
    );

    this.renderer.render({
      model: this.store.getModel(),
      selectedId: this.store.getSelectedId(),
      stateById: this.stateById,
    });
  }
}

const app = new Scene3DApp();
void app.start();
