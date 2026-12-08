import { SceneModel, createDefaultScene } from "./model";

export interface StoreState {
  model: SceneModel;
  selectedId: string | null;
}

type Listener = (state: StoreState) => void;

export class SceneStore {
  private state: StoreState = {
    model: createDefaultScene(),
    selectedId: null,
  };

  private listeners = new Set<Listener>();

  private dirty = false;

  subscribe(listener: Listener): () => void {
    this.listeners.add(listener);
    listener(this.state);
    return () => this.listeners.delete(listener);
  }

  getState(): StoreState {
    return this.state;
  }

  getModel(): SceneModel {
    return this.state.model;
  }

  getSelectedId(): string | null {
    return this.state.selectedId;
  }

  isDirty(): boolean {
    return this.dirty;
  }

  markSaved(): void {
    this.dirty = false;
    this.notify();
  }

  setModel(model: SceneModel, options: { dirty?: boolean; select?: string | null } = {}): void {
    this.state = { model, selectedId: options.select ?? null };
    this.dirty = options.dirty ?? false;
    this.notify();
  }

  applyOp(op: (model: SceneModel) => SceneModel, select?: string | null): void {
    const model = op(this.state.model);
    if (model === this.state.model) return;
    this.state = {
      model,
      selectedId: select !== undefined ? select : this.state.selectedId,
    };
    this.dirty = true;
    this.notify();
  }

  apply(mutator: (model: SceneModel) => void, select?: string | null): void {
    const model = JSON.parse(JSON.stringify(this.state.model)) as SceneModel;
    mutator(model);
    this.state = {
      model,
      selectedId: select !== undefined ? select : this.state.selectedId,
    };
    this.dirty = true;
    this.notify();
  }

  select(id: string | null): void {
    if (this.state.selectedId === id) return;
    this.state = { ...this.state, selectedId: id };
    this.notify();
  }

  private notify(): void {
    for (const listener of this.listeners) {
      listener(this.state);
    }
  }
}
