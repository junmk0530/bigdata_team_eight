// llm.py가 Windows에서 Cursor를 부를 때 쓴다(Python cursor-sdk는 Windows에서 실행되지 않는다).
// stdin: {"prompt","model","cwd"}, 키는 환경변수 CURSOR_API_KEY.
// stdout: {"ok":true,"status","text","error"} 또는 {"ok":false,"error","retryable"}
import { Agent } from "@cursor/sdk";

let raw = "";
for await (const chunk of process.stdin) raw += chunk;
const input = JSON.parse(raw);

try {
  const result = await Agent.prompt(input.prompt, {
    apiKey: process.env.CURSOR_API_KEY,
    model: { id: input.model },
    local: { cwd: input.cwd },
    tools: [],
  });
  const error = result.error ? (result.error.message ?? JSON.stringify(result.error)) : "";
  process.stdout.write(JSON.stringify({ ok: true, status: result.status, text: result.result ?? "", error }));
} catch (error) {
  const message = `${error?.name ?? "Error"} ${error?.message ?? error}`.slice(0, 300);
  process.stdout.write(JSON.stringify({ ok: false, error: message, retryable: Boolean(error?.isRetryable) }));
}
