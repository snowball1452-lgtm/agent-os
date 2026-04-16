declare module "bun:ffi" {
  export const FFIType: any;
  export const suffix: string;
  export class CString {
    constructor(value: any);
    toString(): string;
  }
  export function dlopen(path: string, symbols: any): any;
}

interface ImportMeta {
  dir: string;
}
