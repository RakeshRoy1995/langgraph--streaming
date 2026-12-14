/**
 * Stream a chat reply from the backend's POST /chat/stream (Server-Sent Events).
 *
 * EventSource only supports GET, so the stream is read with fetch.
 *
 * handlers: { onMeta, onToolCall, onProducts, onToken, onDone, onError }
 * signal:   optional AbortSignal to stop the stream.
 */
export async function streamChat({ message, threadId, signal, ...handlers }) {
  const res = await fetch("/chat/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, thread_id: threadId }),
    signal,
  });
  if (!res.ok || !res.body) {
    throw new Error(`Backend returned ${res.status}`);
  }

  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";

  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value.replace(/\r\n/g, "\n");

    // Events are separated by a blank line.
    let end;
    while ((end = buffer.indexOf("\n\n")) >= 0) {
      const block = buffer.slice(0, end);
      buffer = buffer.slice(end + 2);
      dispatch(block, handlers);
    }
  }
}

function dispatch(block, handlers) {
  let event = "message";
  const dataLines = [];
  for (const line of block.split("\n")) {
    if (line.startsWith("event:")) event = line.slice(6).trim();
    else if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
  }
  if (!dataLines.length) return;
  const data = JSON.parse(dataLines.join("\n"));

  switch (event) {
    case "meta":
      handlers.onMeta?.(data);
      break;
    case "tool_call":
      handlers.onToolCall?.(data);
      break;
    case "products":
      handlers.onProducts?.(data.products);
      break;
    case "token":
      handlers.onToken?.(data.text);
      break;
    case "done":
      handlers.onDone?.(data.reply);
      break;
    case "error":
      handlers.onError?.(data.message);
      break;
  }
}
