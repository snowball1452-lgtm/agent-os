import { dlopen, FFIType, suffix, CString } from "bun:ffi";
import { resolve } from "path";

const LIB_PATH = resolve(import.meta.dir, "..", "rust", "agent-core", "target", "release", `libagent_core.${suffix}`);

interface RustCore {
  init(config: any): any;
  saveMemory(params: any): { id: number };
  search(query: string, limit?: number): any[];
  memoryGC(params?: any): { decayed: number; removed: number };
  shutdown(): void;
}

export function loadRustCore(): RustCore {
  let lib: any;
  try {
    lib = dlopen(LIB_PATH, {
      agent_core_init: { args: [FFIType.cstring], returns: FFIType.cstring },
      agent_core_save_memory: { args: [FFIType.cstring], returns: FFIType.cstring },
      agent_core_search: { args: [FFIType.cstring], returns: FFIType.cstring },
      agent_core_memory_gc: { args: [FFIType.cstring], returns: FFIType.cstring },
      agent_core_free: { args: [FFIType.cstring], returns: FFIType.void },
      agent_core_shutdown: { args: [], returns: FFIType.void },
    });
  } catch (e) {
    console.warn(`[rust-bridge] native library unavailable: ${e}`);
    return { init: () => ({ status: "fallback" }), saveMemory: () => ({ id: -1 }), search: () => [], memoryGC: () => ({ decayed: 0, removed: 0 }), shutdown: () => {} };
  }

  function callRust(fn: string, params: any): any {
    const input = new CString(JSON.stringify(params));
    const resultPtr = lib.symbols[fn](input);
    const resultStr = new CString(resultPtr).toString();
    lib.symbols.agent_core_free(resultPtr);
    return JSON.parse(resultStr);
  }

  return {
    init: (config) => callRust("agent_core_init", config),
    saveMemory: (params) => callRust("agent_core_save_memory", params),
    search: (query, limit = 10) => callRust("agent_core_search", { query, limit }),
    memoryGC: (params) => callRust("agent_core_memory_gc", params ?? {}),
    shutdown: () => lib.symbols.agent_core_shutdown(),
  };
}
