use once_cell::sync::Lazy;
use serde_json::{json, Value};
use std::ffi::{CStr, CString};
use std::os::raw::c_char;
use std::sync::Mutex;

static MEMORY: Lazy<Mutex<Vec<Value>>> = Lazy::new(|| Mutex::new(Vec::new()));

fn parse_input(input: *const c_char) -> Value {
    if input.is_null() {
        return json!({});
    }
    let c_str = unsafe { CStr::from_ptr(input) };
    let s = c_str.to_str().unwrap_or("{}");
    serde_json::from_str(s).unwrap_or_else(|_| json!({}))
}

fn to_c_string(value: Value) -> *mut c_char {
    CString::new(value.to_string()).unwrap().into_raw()
}

#[no_mangle]
pub extern "C" fn agent_core_init(input: *const c_char) -> *mut c_char {
    let _ = parse_input(input);
    to_c_string(json!({"status":"ok"}))
}

#[no_mangle]
pub extern "C" fn agent_core_save_memory(input: *const c_char) -> *mut c_char {
    let value = parse_input(input);
    let mut lock = MEMORY.lock().unwrap();
    lock.push(value);
    to_c_string(json!({"id": lock.len()}))
}

#[no_mangle]
pub extern "C" fn agent_core_search(input: *const c_char) -> *mut c_char {
    let value = parse_input(input);
    let query = value.get("query").and_then(|v| v.as_str()).unwrap_or("").to_lowercase();
    let limit = value.get("limit").and_then(|v| v.as_u64()).unwrap_or(10) as usize;
    let lock = MEMORY.lock().unwrap();
    let mut out = Vec::new();
    for item in lock.iter().rev() {
        if item.to_string().to_lowercase().contains(&query) {
            out.push(item.clone());
        }
        if out.len() >= limit {
            break;
        }
    }
    to_c_string(json!(out))
}

#[no_mangle]
pub extern "C" fn agent_core_memory_gc(_input: *const c_char) -> *mut c_char {
    to_c_string(json!({"decayed":0,"removed":0}))
}

#[no_mangle]
pub extern "C" fn agent_core_shutdown() {}

#[no_mangle]
pub extern "C" fn agent_core_free(ptr: *mut c_char) {
    if ptr.is_null() {
        return;
    }
    unsafe {
        let _ = CString::from_raw(ptr);
    }
}
