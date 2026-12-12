//! JSON-RPC 2.0 line framing (client side).

use serde_json::{json, Value};

/// One decoded line from the engine's stdout.
#[derive(Debug, PartialEq)]
pub enum Incoming {
    Reply {
        id: u64,
        result: Result<Value, RpcFailure>,
    },
    Event {
        method: String,
        params: Value,
    },
}

#[derive(Debug, PartialEq, Clone)]
pub struct RpcFailure {
    pub code: i64,
    pub message: String,
    pub data: Option<Value>,
}

pub fn encode_request(id: u64, method: &str, params: &Value) -> String {
    let mut s = json!({"jsonrpc": "2.0", "id": id, "method": method, "params": params}).to_string();
    s.push('\n');
    s
}

/// Decode a stdout line; `None` for anything that is not a protocol message.
pub fn decode_line(line: &str) -> Option<Incoming> {
    let v: Value = serde_json::from_str(line.trim()).ok()?;
    let obj = v.as_object()?;
    if obj.get("jsonrpc")? != "2.0" {
        return None;
    }
    if let Some(id) = obj.get("id").and_then(Value::as_u64) {
        let result = match obj.get("error") {
            Some(e) => Err(RpcFailure {
                code: e.get("code").and_then(Value::as_i64).unwrap_or(0),
                message: e
                    .get("message")
                    .and_then(Value::as_str)
                    .unwrap_or("")
                    .to_string(),
                data: e.get("data").cloned(),
            }),
            None => Ok(obj.get("result").cloned().unwrap_or(Value::Null)),
        };
        return Some(Incoming::Reply { id, result });
    }
    let method = obj.get("method")?.as_str()?.to_string();
    Some(Incoming::Event {
        method,
        params: obj.get("params").cloned().unwrap_or(Value::Null),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reply_error_and_event_lines() {
        let r = decode_line(r#"{"jsonrpc":"2.0","id":3,"result":{"a":1}}"#).unwrap();
        assert_eq!(
            r,
            Incoming::Reply {
                id: 3,
                result: Ok(json!({"a": 1}))
            }
        );
        let e = decode_line(
            r#"{"jsonrpc":"2.0","id":4,"error":{"code":-32004,"message":"OUT_OF_RANGE","data":{"message":"x"}}}"#,
        );
        match e.unwrap() {
            Incoming::Reply {
                id: 4,
                result: Err(f),
            } => assert_eq!(f.code, -32004),
            other => panic!("{other:?}"),
        }
        let ev = decode_line(r#"{"jsonrpc":"2.0","method":"event.knob","params":{"x":1}}"#);
        assert!(matches!(ev, Some(Incoming::Event { .. })));
        assert!(decode_line("hello").is_none());
        assert!(decode_line(r#"{"id":1}"#).is_none());
    }

    #[test]
    fn request_is_one_compact_line() {
        let s = encode_request(7, "engine.hello", &json!({}));
        assert!(s.ends_with('\n') && s.matches('\n').count() == 1);
        assert!(s.contains("\"id\":7"));
    }
}
