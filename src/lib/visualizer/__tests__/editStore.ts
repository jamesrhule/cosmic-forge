import { crc32, gunzipSync, gzipSync } from "node:zlib";

/**
 * Change a packed Zarr store for a test: read its entries (they are stored, not
 * deflated: `pack_store`), edit some, and write a zip again.
 */
export function editStore(
  store: ArrayBuffer,
  edit: (entries: Map<string, Buffer>) => void,
): ArrayBuffer {
  const zip = Buffer.from(store);
  const end = zip.lastIndexOf(Buffer.from("PK\x05\x06", "latin1"));
  const entries = new Map<string, Buffer>();
  let at = zip.readUInt32LE(end + 16);
  for (let i = zip.readUInt16LE(end + 10); i > 0; i--) {
    const size = zip.readUInt32LE(at + 20);
    const [name, extra, comment] = [28, 30, 32].map((o) => zip.readUInt16LE(at + o));
    const local = zip.readUInt32LE(at + 42);
    const data = local + 30 + zip.readUInt16LE(local + 26) + zip.readUInt16LE(local + 28);
    entries.set(zip.toString("utf8", at + 46, at + 46 + name), zip.subarray(data, data + size));
    at += 46 + name + extra + comment;
  }
  edit(entries);

  const files: Buffer[] = [];
  const directory: Buffer[] = [];
  let offset = 0;
  for (const [name, data] of entries) {
    const head = Buffer.alloc(30);
    head.writeUInt32LE(0x04034b50, 0);
    head.writeUInt16LE(20, 4);
    head.writeUInt32LE(crc32(data), 14);
    head.writeUInt32LE(data.length, 18);
    head.writeUInt32LE(data.length, 22);
    head.writeUInt16LE(Buffer.byteLength(name), 26);
    const listed = Buffer.alloc(46);
    listed.writeUInt32LE(0x02014b50, 0);
    head.copy(listed, 6, 4, 30);
    listed.writeUInt16LE(20, 4);
    listed.writeUInt32LE(offset, 42);
    files.push(head, Buffer.from(name), data);
    directory.push(listed, Buffer.from(name));
    offset += head.length + Buffer.byteLength(name) + data.length;
  }
  const listing = Buffer.concat(directory);
  const tail = Buffer.alloc(22);
  tail.writeUInt32LE(0x06054b50, 0);
  tail.writeUInt16LE(entries.size, 8);
  tail.writeUInt16LE(entries.size, 10);
  tail.writeUInt32LE(listing.length, 12);
  tail.writeUInt32LE(offset, 16);
  const out = Buffer.concat([...files, listing, tail]);
  return out.buffer.slice(out.byteOffset, out.byteOffset + out.length) as ArrayBuffer;
}

/** Replace a float64 array of the store, element by element. */
export function editArray(
  entries: Map<string, Buffer>,
  path: string,
  value: (old: number, i: number) => number,
): void {
  const chunk = [...entries.keys()].filter((name) => name.startsWith(`${path}/c/`));
  if (chunk.length !== 1) throw new Error(`${path} has ${chunk.length} chunks`);
  const raw = gunzipSync(entries.get(chunk[0])!);
  for (let i = 0; i < raw.length / 8; i++)
    raw.writeDoubleLE(value(raw.readDoubleLE(8 * i), i), 8 * i);
  entries.set(chunk[0], gzipSync(raw));
}

/** Change the root's manifest. */
export function editManifest(
  entries: Map<string, Buffer>,
  change: (manifest: Record<string, never>) => void,
): void {
  const root = JSON.parse(entries.get("zarr.json")!.toString("utf8"));
  const manifest = JSON.parse(root.attributes.manifest_json);
  change(manifest);
  root.attributes.manifest_json = JSON.stringify(manifest);
  entries.set("zarr.json", Buffer.from(JSON.stringify(root)));
}
