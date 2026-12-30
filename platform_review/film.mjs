// Turns browser frames into short films. Waiting time is left out, a virtual camera moves to the
// activity, and the captions are drawn below the picture. The page under test is never changed.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { readdir } from "node:fs/promises";
import { join } from "node:path";

/** The browser must start with these, so that a zoomed picture stays sharp. */
export const SHARP = ["--force-device-scale-factor=2", "--high-dpi-support=1"];

const FPS = 25;
const FRAME = 1000 / FPS;
const PLAYBACK_SPEED = 2.2;
const LONGEST_WAIT = 120; // A picture that does not change is shown no longer than this.
const CAMERA_MOVE = 320;
const RING = 520;
const PICTURE = { width: 1280, height: 800 };
const BAR = 96; // The whole height must be a multiple of 16 for the encoder.
const MOST_ZOOM = 1.9;

const pause = (ms) => new Promise((done) => setTimeout(done, ms));

/** FFmpeg from FFMPEG_PATH, or the small one that Playwright installs with its browsers. */
async function findFfmpeg() {
  if (process.env.FFMPEG_PATH) return process.env.FFMPEG_PATH;
  const home = process.env.PLAYWRIGHT_BROWSERS_PATH ?? join(process.env.LOCALAPPDATA ?? "", "ms-playwright");
  const versions = (await readdir(home).catch(() => []))
    .filter((name) => name.startsWith("ffmpeg-")).sort((a, b) => a.split("-")[1] - b.split("-")[1]);
  assert.ok(versions.length, "FFmpeg was not found. Run: npx playwright install ffmpeg");
  return join(home, versions.at(-1), "ffmpeg-win64.exe");
}

async function encoder(ffmpeg, path) {
  const child = spawn(ffmpeg, [
    "-loglevel", "error", "-f", "image2pipe", "-framerate", String(FPS), "-c:v", "mjpeg", "-i", "pipe:0", "-y", "-an",
    "-c:v", "libvpx-vp9", "-crf", "36", "-b:v", "0", "-deadline", "good", "-cpu-used", "5", "-row-mt", "1", "-g", "125",
    "-pix_fmt", "yuv420p", path,
  ], { stdio: ["pipe", "ignore", "inherit"] });
  const ended = new Promise((done, failed) => {
    child.once("error", failed);
    child.once("exit", (code) => (code ? failed(new Error(`FFmpeg stopped with ${code}`)) : done()));
  });
  let frames = 0;
  return {
    async write(jpeg) {
      frames += 1;
      if (!child.stdin.write(jpeg)) await new Promise((ready) => child.stdin.once("drain", ready));
    },
    async close() {
      child.stdin.end();
      await ended;
      return Math.round(frames / FPS);
    },
  };
}

/** Runs in the drawing page. Draws one picture of the film and returns it as a JPEG. */
function drawingTools({ width, height, bar }) {
  const canvas = document.body.appendChild(Object.assign(document.createElement("canvas"), { width, height: height + bar }));
  const pen = canvas.getContext("2d", { willReadFrequently: true });
  const font = (weight, size) => { pen.font = `${weight} ${size}px "Segoe UI", sans-serif`; };
  const colours = { "": "#17352c", PASS: "#17693b", FAIL: "#a4161a", "NOT RUN": "#7a5200" };
  let source;
  const cut = (text, room) => {
    if (pen.measureText(text).width <= room) return text;
    let short = text;
    while (pen.measureText(`${short}…`).width > room) short = short.slice(0, -1);
    return `${short.trimEnd()}…`;
  };
  const jpeg = async () => {
    const blob = await new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.93));
    const bytes = new Uint8Array(await blob.arrayBuffer());
    let text = "";
    for (let at = 0; at < bytes.length; at += 32768) text += String.fromCharCode(...bytes.subarray(at, at + 32768));
    return btoa(text);
  };
  window.loadFrame = async (data) => {
    source?.close();
    source = await createImageBitmap(await (await fetch(`data:image/jpeg;base64,${data}`)).blob());
  };
  window.drawFrame = async ({ size, camera, ring, caption }) => {
    pen.fillStyle = "#dfe5e1";
    pen.fillRect(0, 0, width, height);
    const fit = Math.min(width / size.width, height / size.height);
    const scale = fit * camera.zoom;
    const left = width / 2 - camera.x * scale;
    const top = height / 2 - camera.y * scale;
    pen.imageSmoothingQuality = "high";
    pen.save();
    pen.beginPath();
    pen.rect(0, 0, width, height);
    pen.clip();
    pen.drawImage(source, left, top, size.width * scale, size.height * scale);
    if (ring) {
      pen.globalAlpha = ring.strength;
      pen.strokeStyle = "#ff7a00";
      pen.lineWidth = 5;
      pen.beginPath();
      pen.roundRect(left + ring.x * scale - 7, top + ring.y * scale - 7, ring.width * scale + 14, ring.height * scale + 14, 12);
      pen.stroke();
    }
    pen.restore();
    pen.fillStyle = colours[caption.state] ?? colours[""];
    pen.fillRect(0, height, width, bar);
    pen.fillStyle = "white";
    pen.textBaseline = "middle";
    pen.textAlign = "left";
    font(700, 32);
    pen.fillText(caption.id, 24, height + bar / 2);
    font(600, 21);
    pen.fillText(cut(caption.text, 960), 104, height + 30);
    font(400, 18);
    pen.fillText(cut([caption.expected && `Expected: ${caption.expected}`, caption.who].filter(Boolean).join("   |   "), 960), 104, height + 62);
    pen.textAlign = "right";
    font(700, 26);
    pen.fillText(caption.state, width - 24, height + 30);
    font(400, 17);
    pen.fillText(caption.count, width - 24, height + 62);
    return jpeg();
  };
  window.drawCard = async ({ small, title, lines }) => {
    pen.fillStyle = "#17352c";
    pen.fillRect(0, 0, width, height + bar);
    pen.fillStyle = "white";
    pen.textAlign = "left";
    pen.textBaseline = "alphabetic";
    const start = (height + bar) / 2 - lines.length * 19 - 20;
    font(600, 22);
    pen.fillText(small, 120, start - 66);
    font(700, 58);
    pen.fillText(title, 120, start);
    font(400, 24);
    lines.forEach((line, i) => pen.fillText(cut(line, width - 240), 120, start + 58 + i * 38));
    return jpeg();
  };
}

/** Draws the films. One film for each chapter, and all of them after each other in one long film. */
export class Studio {
  static async open(browser, longFilm) {
    const studio = new Studio();
    studio.ffmpeg = await findFfmpeg();
    studio.context = await browser.newContext();
    studio.page = await studio.context.newPage();
    await studio.page.evaluate(drawingTools, { ...PICTURE, bar: BAR });
    studio.long = await encoder(studio.ffmpeg, longFilm);
    return studio;
  }

  async card(card, ms, films = [this.long]) {
    const picture = Buffer.from(await this.page.evaluate((content) => window.drawCard(content), card), "base64");
    for (let i = 0; i < ms / FRAME; i += 1) for (const film of films) await film.write(picture);
  }

  /** Writes one chapter and returns its length in seconds. */
  async develop(path, card, film) {
    const own = await encoder(this.ffmpeg, path);
    const films = [own, this.long];
    await this.card(card, 1100, films);
    let frame;
    let loaded;
    let clock = 0;
    let drawnUntil = 0;
    let lastKey;
    let picture;
    let caption = { id: "", text: "", expected: "", who: "", state: "", count: "" };
    let ring;
    let from = { x: PICTURE.width / 2, y: PICTURE.height / 2, zoom: 1 };
    let to = from;
    let moved = -CAMERA_MOVE;
    const cameraAt = (time) => {
      const part = Math.min(1, Math.max(0, (time - moved) / CAMERA_MOVE));
      const eased = part * part * (3 - 2 * part);
      return Object.fromEntries(Object.keys(to).map((key) => [key, from[key] + (to[key] - from[key]) * eased]));
    };
    const roll = async (ms) => {
      if (!frame) return;
      clock += ms;
      for (; drawnUntil < clock; drawnUntil += FRAME) {
        const strength = ring && drawnUntil - ring.start < RING ? Math.min(1, 2 - (2 * (drawnUntil - ring.start)) / RING) : 0;
        const shot = { size: frame.size, camera: cameraAt(drawnUntil), ring: strength > 0 ? { ...ring, strength } : null, caption };
        const key = JSON.stringify([frame.at, shot]);
        if (key !== lastKey) {
          if (loaded !== frame) await this.page.evaluate((data) => window.loadFrame(data), frame.data);
          loaded = frame;
          picture = Buffer.from(await this.page.evaluate((content) => window.drawFrame(content), shot), "base64");
          lastKey = key;
        }
        for (const one of films) await one.write(picture);
      }
    };
    let before;
    for (const event of film.events.sort((a, b) => a.at - b.at)) {
      if (before !== undefined) await roll(Math.min((event.at - before) / PLAYBACK_SPEED, LONGEST_WAIT));
      before = event.at;
      if (event.type === "frame") {
        if (frame && frame.size.width !== event.size.width) {
          from = to = { x: event.size.width / 2, y: event.size.height / 2, zoom: 1 };
        }
        frame = event;
      } else if (event.type === "caption") caption = event.caption;
      else if (event.type === "hold") await roll(event.ms);
      else if (event.type === "ring") {
        ring = { ...event.box, start: drawnUntil };
        await roll(240);
      } else if (event.type === "camera") {
        const goal = event.camera ?? { x: event.size.width / 2, y: event.size.height / 2, zoom: 1 };
        if (JSON.stringify(goal) === JSON.stringify(to)) continue;
        from = cameraAt(drawnUntil);
        to = goal;
        moved = drawnUntil;
        await roll(event.camera ? CAMERA_MOVE : 0);
      }
    }
    film.events = [];
    return own.close();
  }

  async close() {
    const seconds = await this.long.close();
    await this.context.close();
    return seconds;
  }
}

/** Collects what one chapter needs: the frames of the page, and what happens when. */
export class Film {
  constructor(page) {
    this.page = page;
    this.events = [];
    this.view = null;
  }

  add(type, more = {}) {
    if (this.session) this.events.push({ type, at: Date.now(), ...more });
  }

  /** Starts with the first page that belongs in the film. */
  async start() {
    if (this.session) return;
    this.session = await this.page.context().newCDPSession(this.page);
    this.session.on("Page.screencastFrame", ({ data, metadata, sessionId }) => {
      this.session.send("Page.screencastFrameAck", { sessionId }).catch(() => {});
      const size = { width: metadata.deviceWidth, height: metadata.deviceHeight };
      // A screenshot of a whole page changes the size of the window for a moment.
      const { width, height } = this.page.viewportSize();
      if (size.width !== width || size.height !== height) return;
      this.latest = { type: "frame", at: metadata.timestamp * 1000, data, size };
      if (!this.paused) this.events.push(this.latest);
    });
    await this.session.send("Page.startScreencast", { format: "jpeg", quality: 82, maxWidth: 2560, maxHeight: 1600 });
    await this.painted();
  }

  async stop() {
    await this.session?.send("Page.stopScreencast").catch(() => {});
  }

  /** Waits until the page is drawn and its picture has arrived. */
  async painted() {
    await this.page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))));
    await pause(110);
  }

  /** Runs something that does not belong in the film, such as loading a page or taking a screenshot. */
  async without(work) {
    this.paused = true;
    try {
      return await work();
    } finally {
      await this.painted();
      this.paused = false;
      if (this.latest) this.events.push({ ...this.latest, at: Date.now() });
    }
  }

  /** Shows the present picture this long, without making the test wait. */
  async hold(ms) {
    await this.painted();
    this.add("hold", { ms });
  }

  /** The smallest box around the visible part of some elements. */
  async box(target) {
    return target.evaluateAll((parts) => {
      const boxes = parts.map((part) => {
        const box = part.getBoundingClientRect();
        let [left, top, right, bottom] = [Math.max(0, box.left), Math.max(0, box.top), Math.min(innerWidth, box.right), Math.min(innerHeight, box.bottom)];
        // What has scrolled out of a list or a chat is not visible.
        for (let around = part.parentElement; around && around !== document.body; around = around.parentElement) {
          if (getComputedStyle(around).overflowY === "visible") continue;
          const edge = around.getBoundingClientRect();
          [left, top, right, bottom] = [Math.max(left, edge.left), Math.max(top, edge.top), Math.min(right, edge.right), Math.min(bottom, edge.bottom)];
        }
        return { left, top, right, bottom };
      }).filter(({ left, top, right, bottom }) => right > left && bottom > top);
      if (!boxes.length) return null;
      const left = Math.min(...boxes.map((box) => box.left));
      const top = Math.min(...boxes.map((box) => box.top));
      return { x: left, y: top, width: Math.max(...boxes.map((box) => box.right)) - left, height: Math.max(...boxes.map((box) => box.bottom)) - top };
    });
  }

  /** Moves the camera so that the target fills the picture. */
  async zoom(target, { keep = false } = {}) {
    const box = await this.box(target);
    if (!box) return null;
    const size = this.page.viewportSize();
    const seen = this.view;
    const inside = seen && box.x >= seen.x + 10 && box.y >= seen.y + 10 &&
      box.x + box.width <= seen.x + seen.width - 10 && box.y + box.height <= seen.y + seen.height - 10;
    // A camera that already shows the control stays where it is, so the film is calm.
    if (keep && inside) return box;
    const zoom = Math.min(MOST_ZOOM, Math.max(1, Math.min(size.width / (box.width + 80), size.height / (box.height + 80))));
    const [width, height] = [size.width / zoom, size.height / zoom];
    const place = (middle, part, whole) => Math.min(whole - part / 2, Math.max(part / 2, middle));
    const camera = {
      x: Math.round(place(box.x + box.width / 2, width, size.width)),
      y: Math.round(place(box.y + box.height / 2, height, size.height)),
      zoom: Math.round(zoom * 100) / 100,
    };
    this.view = { x: camera.x - width / 2, y: camera.y - height / 2, width, height };
    this.add("camera", { camera, size });
    return box;
  }

  wide() {
    this.view = null;
    this.add("camera", { size: this.page.viewportSize() });
  }

  /** Moves to a control and marks it. */
  async point(target) {
    const box = await this.zoom(target, { keep: true });
    if (box) this.add("ring", { box });
  }
}
