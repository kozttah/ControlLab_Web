// One invocation per scalar control, ordered [node][policy][component].
const code = `
@group(0) @binding(0) var<storage,read> bounds: array<vec2f>;
@group(0) @binding(1) var<storage,read_write> actions: array<f32>;
@group(0) @binding(2) var<uniform> params: vec4u;

fn mix32(input: u32) -> u32 {
  var v = input;
  v = (v ^ (v >> 16u)) * 0x7feb352du;
  v = (v ^ (v >> 15u)) * 0x846ca68bu;
  return v ^ (v >> 16u);
}

@compute @workgroup_size(64)
fn main(@builtin(global_invocation_id) id: vec3u) {
  let i = id.x + id.y * params.y;
  if (i >= arrayLength(&actions)) { return; }
  let b = bounds[i % arrayLength(&bounds)];
  let bits = mix32(mix32(i + 1u) ^ params.x);
  let t = f32(bits >> 8u) * (1.0 / 16777216.0);
  actions[i] = clamp(b.x + t * (b.y - b.x), b.x, b.y);
}`;

export function plan(limits, {nodes, policies, bounds, seed, budgetBytes}) {
  if (![nodes, policies, budgetBytes].every(n => Number.isSafeInteger(n) && n > 0)
      || !Number.isInteger(seed) || seed < 0 || seed > 0xffffffff
      || !Array.isArray(bounds) || !bounds.length) throw RangeError("Dimensões, orçamento ou semente");
  const count = nodes * policies * bounds.length;
  const bytes = 4 * count;
  const total = bytes + 8 * bounds.length + 16;
  const max = Math.min(limits.maxBufferSize, limits.maxStorageBufferBindingSize);
  if (!Number.isSafeInteger(total) || count > 0x7fffffff || total > budgetBytes
      || bytes > max || 8 * bounds.length > max) throw RangeError("Memória");
  const side = limits.maxComputeWorkgroupsPerDimension;
  const x = Math.min(side, Math.ceil(count / 64));
  const y = Math.ceil(count / (64 * x));
  if (y > side || x * y * 64 > 2**32) throw RangeError("Despacho");
  const pairs = new Float32Array(bounds.length * 2);
  for (let j = 0; j < bounds.length; j++) {
    const pair = bounds[j];
    if (!Array.isArray(pair) || pair.length !== 2 || !pair.every(Number.isFinite))
      throw RangeError("Limites");
    const [a,b] = pair.map(Math.fround);
    if (pair[0] > pair[1] || !Number.isFinite(Math.fround(b-a))
        || Math.max(Math.abs(a),Math.abs(b)) > 1.7e38) throw RangeError("Limites");
    pairs.set([a,b],2*j);
  }
  return {count, bytes, total, pairs, x, y};
}

// Caller owns the resident buffers until destroy(). No CPU readback here.
export async function initialize(device, options) {
  const layout = plan(device.limits, options);
  const {bytes,pairs,x,y} = layout;
  const params = new Uint32Array([options.seed,64*x,0,0]);
  const pipe = await device.createComputePipelineAsync({
    layout:"auto", compute:{module:device.createShaderModule({code}),entryPoint:"main"}
  });
  const buffers = [];
  const destroy = () => buffers.forEach(buffer => buffer.destroy());
  const make = (size,usage) => {
    const buffer = device.createBuffer({size,usage});
    buffers.push(buffer);
    return buffer;
  };
  const U = GPUBufferUsage;
  let scoped = true;
  device.pushErrorScope("out-of-memory");
  device.pushErrorScope("validation");
  try {
    const limits = make(pairs.byteLength,U.STORAGE | U.COPY_DST);
    const actions = make(bytes,U.STORAGE | U.COPY_SRC | U.COPY_DST);
    const config = make(16,U.UNIFORM | U.COPY_DST);
    device.queue.writeBuffer(limits,0,pairs);
    device.queue.writeBuffer(config,0,params);
    const group = device.createBindGroup({layout:pipe.getBindGroupLayout(0),
      entries:buffers.map((buffer,binding)=>({binding,resource:{buffer}}))});
    const encoder = device.createCommandEncoder();
    const pass = encoder.beginComputePass();
    pass.setPipeline(pipe);
    pass.setBindGroup(0,group);
    pass.dispatchWorkgroups(x,y);
    pass.end();
    device.queue.submit([encoder.finish()]);
    scoped = false;
    const errors = await Promise.all([device.popErrorScope(),device.popErrorScope()]);
    const err = errors.find(Boolean);
    if (err) throw err;
    return {actions,layout,destroy};
  } catch (err) {
    if (scoped) await Promise.all([device.popErrorScope(),device.popErrorScope()]);
    destroy();
    throw err;
  }
}
