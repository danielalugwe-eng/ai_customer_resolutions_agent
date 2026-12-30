import type { SilkColours } from './slides';

const VERTEX =
  'attribute vec2 corner; void main() { gl_Position = vec4(corner, 0., 1.); }';

// Folds of cloth, lit from the upper left. The pointer lifts and lights the cloth, and
// `sweep` is a band of light that crosses it.
const FRAGMENT = `precision highp float;
uniform vec2 size, folds, edge, pointer;
uniform float time, sweep, glow, small;
uniform vec3 colours[5];
vec2 lifted;

float height(vec2 p) {
  vec2 along = normalize(folds), across = vec2(-along.y, along.x), r = p - lifted;
  float a = dot(p, along), b = dot(p, across);
  a += .55 * sin(b * .34 + time * .21) + .24 * sin(b * .83 - time * .17 + 1.7)
    + .06 * sin(b * 2.1 + time * .2) + glow * .42 * exp(-dot(r, r) * .22);
  float w = .62 + .38 * sin(b * .27 - time * .11 + a * .35);
  return .62 * sin(a * 1.15 + time * .1)
    + .36 * w * sin(a * 2.6 + 1.3 + .5 * sin(b * .5 + time * .15))
    + .13 * w * sin(a * 5.3 - .6 + .8 * sin(b * .41 - time * .12))
    + .045 * sin(a * 10.7 + b * .6);
}

void main() {
  vec2 uv = gl_FragCoord.xy / size;
  vec2 view = vec2(9.7 * size.x / size.y, 9.7);
  vec2 middle = mix(vec2(.725, .5), vec2(.5, .36), small);
  vec2 q = (uv - middle) * view, light = (pointer - middle) * view, p = q * .92;
  lifted = light * .92;

  float e = .012, h = height(p);
  vec3 n = normalize(vec3(
    (h - height(p + vec2(e, 0.))) / e * .62, (h - height(p + vec2(0., e))) / e * .62, 1.));
  vec3 key = normalize(vec3(-.55 + (pointer.x - .5) * .5, .62 + (pointer.y - .5) * .3, .62));
  vec3 side = normalize(vec3(.85, .15, .45)), eye = vec3(0., 0., 1.);
  float lit = max(dot(n, key), 0.), fill = max(dot(n, side), 0.);
  float keyShine = max(dot(n, normalize(key + eye)), 0.);
  float sideShine = pow(max(dot(n, normalize(side + eye)), 0.), 14.) * .3;
  float open = smoothstep(-1.15, .7, h);

  float far = smoothstep(edge.x, edge.y,
    q.x / (view.x * mix(.72, .5, small)) * .5 + .5 + h * .05 + q.y * .03);
  vec3 shadow = mix(colours[0], colours[3] * .3, far);
  vec3 cloth = mix(colours[1], colours[3], far);
  vec3 shine = mix(colours[2], colours[4], far);

  vec3 colour = mix(shadow, cloth, clamp(lit * 1.12, 0., 1.) * mix(.45, 1., open));
  colour += cloth * fill * .22 * open;
  colour = mix(colour, shine,
    clamp((pow(keyShine, 9.) * .42 + pow(keyShine, 70.) * .5) * open, 0., 1.));
  colour += shine * sideShine * .35 * open;
  vec2 r = q - light;
  colour += shine * glow * exp(-dot(r, r) * .16) * (.1 + .3 * lit * open);
  float band = (uv.x + uv.y * .28 - sweep) / .13;
  colour += shine * exp(-band * band) * (.05 + .5 * lit * open);

  float grain = fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453);
  gl_FragColor = vec4(pow(clamp(colour, 0., 1.), vec3(1. / 2.2)) + (grain - .5) / 160., 1.);
}`;

export interface SilkFrame {
  /** Colours of two neighbouring slides, and how far the view is from the first to the second. */
  from: SilkColours;
  to: SilkColours;
  mix: number;
  time: number;
  sweep: number;
  glow: number;
  pointer: [number, number];
  small: boolean;
}

const linear = (hex: string) =>
  [1, 3, 5].map((at) => (parseInt(hex.slice(at, at + 2), 16) / 255) ** 2.2);

/** Returns what draws one picture of moving silk, or null where the browser has no WebGL. */
export function weaveSilk(canvas: HTMLCanvasElement, slug: string) {
  const gl = canvas.getContext('webgl', { antialias: false });
  const program = gl?.createProgram();
  if (!gl || !program) return null;
  for (const [type, source] of [
    [gl.VERTEX_SHADER, VERTEX],
    [gl.FRAGMENT_SHADER, FRAGMENT],
  ] as const) {
    const shader = gl.createShader(type)!;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  // One triangle that covers the whole canvas.
  gl.bufferData(
    gl.ARRAY_BUFFER,
    new Float32Array([-1, -1, 3, -1, -1, 3]),
    gl.STATIC_DRAW,
  );
  const corner = gl.getAttribLocation(program, 'corner');
  gl.enableVertexAttribArray(corner);
  gl.vertexAttribPointer(corner, 2, gl.FLOAT, false, 0, 0);
  const at = (name: string) => gl.getUniformLocation(program, name);
  const [size, pointer, time, sweep, glow, small, colours] = [
    'size',
    'pointer',
    'time',
    'sweep',
    'glow',
    'small',
    'colours',
  ].map(at);
  const juniper = slug === 'juniper';
  gl.uniform2fv(at('folds'), juniper ? [1, 0.12] : [0.42, 1]);
  gl.uniform2fv(at('edge'), juniper ? [0.5, 1] : [0.36, 0.72]);

  return (frame: SilkFrame) => {
    const sharpness = Math.min(window.devicePixelRatio, 1.5);
    const width = Math.round(canvas.clientWidth * sharpness);
    const height = Math.round(canvas.clientHeight * sharpness);
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
      gl.viewport(0, 0, width, height);
    }
    const to = frame.to.map(linear);
    gl.uniform3fv(
      colours,
      frame.from.flatMap((hex, row) =>
        linear(hex).map(
          (value, part) => value + (to[row][part] - value) * frame.mix,
        ),
      ),
    );
    gl.uniform2f(size, width, height);
    gl.uniform2f(pointer, frame.pointer[0], 1 - frame.pointer[1]);
    gl.uniform1f(time, frame.time);
    gl.uniform1f(sweep, frame.sweep);
    gl.uniform1f(glow, frame.glow);
    gl.uniform1f(small, frame.small ? 1 : 0);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  };
}
