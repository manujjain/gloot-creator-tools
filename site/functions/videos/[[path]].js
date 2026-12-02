// Serve videos with HTTP Range support (needed for iPhone/Safari playback).
export async function onRequestGet({ request, env }) {
  const assetUrl = new URL(request.url);
  const res = await env.ASSETS.fetch(new Request(assetUrl.toString()));
  if (!res.ok) return res;
  const buf = await res.arrayBuffer();
  const size = buf.byteLength;
  const headers = new Headers({
    "Content-Type": "video/mp4",
    "Accept-Ranges": "bytes",
    "Cache-Control": "public, max-age=86400",
  });
  const range = request.headers.get("Range");
  const m = range && /bytes=(\d*)-(\d*)/.exec(range);
  if (!m) { headers.set("Content-Length", String(size)); return new Response(buf, { status: 200, headers }); }
  let start = m[1] === "" ? size - Number(m[2]) : Number(m[1]);
  let end = m[1] !== "" && m[2] !== "" ? Number(m[2]) : size - 1;
  if (start < 0) start = 0;
  if (end >= size) end = size - 1;
  if (start > end || start >= size) {
    headers.set("Content-Range", `bytes */${size}`);
    return new Response(null, { status: 416, headers });
  }
  headers.set("Content-Range", `bytes ${start}-${end}/${size}`);
  headers.set("Content-Length", String(end - start + 1));
  return new Response(buf.slice(start, end + 1), { status: 206, headers });
}
