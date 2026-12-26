# SPDX-License-Identifier: MPL-2.0
"""Line-delimited JSON-RPC transport for the portable local tool server."""
import base64
import json

from . import APP_NAME

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")


def serve(stream, output, actions, execute, version):
    tools = [{"name": "ocs_" + name, "description": desc,
              "inputSchema": {"type": "object", "properties": props,
                              "required": required, "additionalProperties": False}}
             for name, (desc, props, required) in actions.items()]
    protocol = None

    def send(key, result=None, error=None):
        value = {"error": error} if error else {"result": result}
        print(json.dumps({"jsonrpc": "2.0", "id": key, **value}, ensure_ascii=False), file=output, flush=True)

    for line in stream:
        try:
            msg = json.loads(line)
        except ValueError:
            send(None, error={"code": -32700, "message": "Parse error"})
            continue
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
            send(None, error={"code": -32600, "message": "Invalid request"})
            continue
        if "id" not in msg:
            continue
        key, method, params = msg["id"], msg["method"], msg.get("params", {})
        if not isinstance(params, dict):
            send(key, error={"code": -32602, "message": "Invalid parameters"})
        elif method == "initialize":
            preferred = params.get("protocolVersion")
            protocol = preferred if preferred in VERSIONS else VERSIONS[0]
            send(key, {"protocolVersion": protocol, "capabilities": {"tools": {}},
                       "serverInfo": {"name": "chunchong-shiyin", "title": APP_NAME, "version": version}})
        elif method == "ping":
            send(key, {})
        elif not protocol:
            send(key, error={"code": -32002, "message": "Initialize first"})
        elif method == "tools/list":
            send(key, {"tools": tools})
        elif method == "tools/call":
            tool = params.get("name")
            if tool not in [item["name"] for item in tools]:
                send(key, error={"code": -32602, "message": "Unknown tool"})
                continue
            try:
                data = execute(tool[4:], params.get("arguments", {}), mcp=True)
                audio = data.pop("_audio", None)
                content = [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}]
                if audio:
                    content.append({"type": "audio", "mimeType": "audio/mpeg",
                                    "data": base64.b64encode(audio).decode("ascii")})
                result = {"content": content, "isError": False}
                if protocol in VERSIONS[:2]:
                    result["structuredContent"] = data
                send(key, result)
            except Exception as exc:
                send(key, {"content": [{"type": "text", "text": str(exc)}], "isError": True})
        else:
            send(key, error={"code": -32601, "message": "Method not found"})
