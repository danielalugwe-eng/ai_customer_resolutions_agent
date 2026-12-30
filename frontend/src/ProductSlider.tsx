import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import type { CSSProperties, PointerEvent } from 'react';
import { Link } from 'react-router-dom';
import { PriceDisplay } from './components';
import { Icon } from './icons';
import { weaveSilk } from './silk';
import type { Slide } from './slides';
import type { Product, ProductPreview } from './types';
import './slider.css';

const DRAG_STARTS_AT = 6;
const SWEEP_END = 1.6;

const wrap = (value: number, length: number) =>
  ((value % length) + length) % length;
const clamp = (value: number, low: number, high: number) =>
  Math.max(low, Math.min(high, value));

/** How far a slide is from the middle, by the shortest way round: 1 is the next one. */
function distance(index: number, position: number, length: number) {
  const ahead = wrap(index - position, length);
  return ahead > length / 2 ? ahead - length : ahead;
}

const isSmall = () => window.innerWidth <= 820;
const gapOf = (stage: HTMLElement) =>
  stage.clientWidth * (isSmall() ? 0.56 : 0.29);

function Price({ product }: { product: Product }) {
  return (
    <>
      {product.variants.length > 1 && 'From '}
      <PriceDisplay
        amount={product.price_from_minor}
        currency={product.currency}
      />
    </>
  );
}

export function ProductSlider({
  slides,
  slug,
}: {
  slides: Slide[];
  slug: string;
}) {
  // Counts on past the last slide, so the products always keep moving the same way.
  const [turn, setTurn] = useState(0);
  const [playing, setPlaying] = useState(
    () => !window.matchMedia?.('(prefers-reduced-motion: reduce)').matches,
  );
  const root = useRef<HTMLElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const pictures = useRef<HTMLDivElement>(null);
  const motion = useRef({
    turn: 0,
    position: 0,
    sweep: SWEEP_END,
    pointer: [0.7, 0.5] as [number, number],
    hovered: false,
    playing,
    wake: () => {},
  });
  const drag = useRef<{
    id: number;
    x: number;
    position: number;
    speed: number;
    lastX: number;
    lastTime: number;
    moved: boolean;
  } | null>(null);
  const dragged = useRef(false);
  const shown = wrap(turn, slides.length);

  useEffect(() => {
    const state = motion.current;
    if (state.turn !== turn) state.sweep = -0.35;
    state.turn = turn;
    state.playing = playing;
    state.wake();
  }, [turn, playing]);

  // Not useEffect: React can clean that up after the slideshow has left the page, and a
  // last frame would then look for elements that are gone.
  useLayoutEffect(() => {
    const state = motion.current;
    const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)');
    const cloth = canvas.current!;
    let draw = weaveSilk(cloth, slug);
    let request = 0;
    let last = 0;
    let time = 20;
    let glow = 0;
    const [x, y] = state.pointer;
    const light: [number, number] = [x, y];

    function frame(now: number) {
      request = 0;
      if (root.current!.getBoundingClientRect().bottom < 0) return;
      const seconds = Math.min(0.05, (now - last) / 1000);
      last = now;
      const still = Boolean(reduced?.matches);
      if (state.playing && !still) time += seconds;
      const left = state.turn - state.position;
      const settled = still || Math.abs(left) < 0.0004;
      if (!drag.current?.moved)
        state.position = settled
          ? state.turn
          : state.position + left * (1 - Math.exp(-seconds * 4.4));
      state.sweep = still
        ? SWEEP_END
        : Math.min(SWEEP_END, state.sweep + seconds * 0.95);
      const follow = 1 - Math.exp(-seconds * 3.5);
      const wanted = state.hovered && !still ? 1 : 0;
      glow += (wanted - glow) * follow;
      light[0] += (state.pointer[0] - light[0]) * follow;
      light[1] += (state.pointer[1] - light[1]) * follow;

      const gap = gapOf(stage.current!);
      [...pictures.current!.children].forEach((item, index) => {
        const away = distance(index, state.position, slides.length);
        const near = 1 - Math.min(Math.abs(away), 1);
        const float = still ? 0 : Math.sin(time * 0.7 + index * 2) * 5 * near;
        const turned = still ? 0 : (light[0] - 0.7) * 12 * near;
        const { style } = item as HTMLElement;
        style.opacity = String(
          away < 0
            ? clamp(1 + away * 1.7, 0, 1)
            : clamp(1 - (away - 1) * 2.4, 0, 1),
        );
        style.zIndex = near > 0.5 ? '2' : '1';
        style.pointerEvents = away < -0.4 || away > 1.3 ? 'none' : 'auto';
        style.transform = `translate(-50%, -50%) translate3d(${away * gap}px, ${float + (1 - near) * 30}px, 0) perspective(1200px) rotateY(${turned - away * 16}deg) scale(${0.5 + near * 0.5})`;
      });

      const from = Math.floor(state.position);
      draw?.({
        from: slides[wrap(from, slides.length)].colours,
        to: slides[wrap(from + 1, slides.length)].colours,
        mix: state.position - from,
        time,
        sweep: state.sweep,
        glow,
        pointer: light,
        small: isSmall(),
      });
      const changing =
        !settled ||
        state.sweep < SWEEP_END ||
        Math.abs(wanted - glow) > 0.01 ||
        Math.abs(state.pointer[0] - light[0]) > 0.002 ||
        Math.abs(state.pointer[1] - light[1]) > 0.002;
      if (!still && (state.playing || changing)) state.wake();
    }
    state.wake = () => {
      request ||= requestAnimationFrame(frame);
    };
    function lost() {
      draw = null;
      cloth.hidden = true;
    }
    state.wake();
    cloth.addEventListener('webglcontextlost', lost);
    window.addEventListener('resize', state.wake);
    window.addEventListener('scroll', state.wake, { passive: true });
    return () => {
      cancelAnimationFrame(request);
      cloth.removeEventListener('webglcontextlost', lost);
      window.removeEventListener('resize', state.wake);
      window.removeEventListener('scroll', state.wake);
      state.wake = () => {};
    };
  }, [slides, slug]);

  function show(index: number) {
    setTurn((value) => value + distance(index, value, slides.length));
  }

  function press(event: PointerEvent) {
    dragged.current = false;
    if (event.button || (event.target as Element).closest('a')) return;
    drag.current = {
      id: event.pointerId,
      x: event.clientX,
      position: motion.current.position,
      speed: 0,
      lastX: event.clientX,
      lastTime: event.timeStamp,
      moved: false,
    };
  }

  function move(event: PointerEvent) {
    const held = drag.current;
    if (held?.id !== event.pointerId) return;
    const moved = event.clientX - held.x;
    if (!held.moved) {
      if (Math.abs(moved) < DRAG_STARTS_AT) return;
      held.moved = dragged.current = true;
      stage.current!.setPointerCapture(event.pointerId);
    }
    const took = Math.max(1, event.timeStamp - held.lastTime);
    held.speed = 0.6 * held.speed + (0.4 * (held.lastX - event.clientX)) / took;
    held.lastX = event.clientX;
    held.lastTime = event.timeStamp;
    motion.current.position =
      held.position + clamp(-moved / gapOf(stage.current!), -1.2, 1.2);
    motion.current.wake();
  }

  function release(event: PointerEvent) {
    const held = drag.current;
    if (held?.id !== event.pointerId) return;
    drag.current = null;
    if (!held.moved) return;
    const target = Math.round(motion.current.position + held.speed * 0.35);
    setTurn(clamp(target, turn - 1, turn + 1));
    motion.current.wake();
  }

  return (
    <section
      ref={root}
      className="slider"
      aria-roledescription="carousel"
      aria-label="Featured products"
      style={
        {
          '--shade': slides[shown].colours[0],
          '--cloth': slides[shown].colours[1],
          '--far': slides[shown].colours[3],
        } as CSSProperties
      }
      onKeyDown={(event) => {
        const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
        if (!step) return;
        event.preventDefault();
        setTurn((value) => value + step);
        // The words of the old slide leave the page, and the focus must not leave with them.
        if ((event.target as Element).closest('.slider-word'))
          event.currentTarget
            .querySelectorAll<HTMLElement>('.slider-picks button')
            .item((shown + step + slides.length) % slides.length)
            .focus();
      }}
      onPointerMove={(event) => {
        if (event.pointerType !== 'mouse') return;
        const box = event.currentTarget.getBoundingClientRect();
        motion.current.pointer = [
          (event.clientX - box.left) / box.width,
          (event.clientY - box.top) / box.height,
        ];
        motion.current.hovered = true;
        motion.current.wake();
      }}
      onPointerLeave={() => {
        motion.current.hovered = false;
        motion.current.wake();
      }}
    >
      <canvas ref={canvas} className="slider-silk" aria-hidden="true" />
      <div
        ref={stage}
        className="slider-stage container"
        onPointerDown={press}
        onPointerMove={move}
        onPointerUp={release}
        onPointerCancel={release}
      >
        <div className="slider-words" aria-live={playing ? 'off' : 'polite'}>
          {slides.map(({ product, line }, index) => {
            const { name, category, image } = product;
            const preview: ProductPreview = { name, category, image };
            return (
              <div
                key={product.id}
                className={`slider-word ${index === shown ? 'shown' : ''}`}
                role="group"
                aria-roledescription="slide"
                aria-label={`${index + 1} of ${slides.length}`}
                inert={index !== shown}
              >
                <h2>{name}</h2>
                <p>{line}</p>
                <div className="slider-buy">
                  <Link
                    className="button"
                    to={`/${slug}/products/${product.id}`}
                    state={{ preview }}
                    aria-label={`View ${name}`}
                  >
                    View details <Icon name="arrow" />
                  </Link>
                  <strong>
                    <Price product={product} />
                  </strong>
                </div>
              </div>
            );
          })}
        </div>
        <div ref={pictures} className="slider-pictures" aria-hidden="true">
          {slides.map(({ product, cutout }, index) => (
            <img
              key={product.id}
              src={cutout}
              alt=""
              draggable={false}
              onClick={() => {
                if (!dragged.current) show(index);
              }}
            />
          ))}
        </div>
      </div>
      <div className="slider-foot">
        <div className="container">
          <div className="slider-keys">
            <button
              type="button"
              aria-label="Previous product"
              onClick={() => setTurn((value) => value - 1)}
            >
              <Icon name="previous" />
            </button>
            <button
              type="button"
              className="slider-pause"
              aria-label={
                playing ? 'Pause the slideshow' : 'Play the slideshow'
              }
              onClick={() => setPlaying((value) => !value)}
            >
              <Icon name={playing ? 'pause' : 'play'} />
            </button>
            <button
              type="button"
              aria-label="Next product"
              onClick={() => setTurn((value) => value + 1)}
            >
              <Icon name="next" />
            </button>
          </div>
          <p className="slider-notes">
            <Link to={`/${slug}/catalogue`}>Explore the collection</Link>
            <span>AI-generated images</span>
          </p>
          <div
            className="slider-picks"
            role="group"
            aria-label="Choose a product"
          >
            {slides.map(({ product }, index) => (
              <button
                type="button"
                key={product.id}
                aria-current={index === shown ? 'true' : undefined}
                onClick={() => show(index)}
              >
                {index === shown && (
                  <i
                    key={turn}
                    className={playing ? 'running' : ''}
                    onAnimationEnd={() => setTurn((value) => value + 1)}
                  />
                )}
                <span className="slider-name">{product.name}</span>
                <Price product={product} />
              </button>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}
