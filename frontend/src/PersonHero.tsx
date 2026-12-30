import { useEffect, useState } from 'react';
import type { CSSProperties } from 'react';
import { Link } from 'react-router-dom';
import harbor from './assets/people/harbor.webp';
import juniper from './assets/people/juniper.webp';
import { PriceDisplay } from './components';
import { Icon } from './icons';
import type { Product } from './types';
import './person-hero.css';

interface Scene {
  picture: string;
  alt: string;
  opening: string;
  /** The headline changes between these. The first one is its name for a screen reader. */
  endings: string[];
  line: string;
  /** A product of this shop that can be seen in the picture. */
  productId: string;
  ribbon: string[];
}

const ENDING_STAYS = 3200;

const SCENES: Record<string, Scene> = {
  juniper: {
    picture: juniper,
    alt: 'A smiling woman in a cream jumper with a tan crossbody bag.',
    opening: 'Made for your',
    endings: ['kind of day.', 'early starts.', 'long walks.', 'slow Sundays.'],
    ribbon: ['To carry', 'To wear', 'To listen', 'To wander'],
    line: 'Easy pieces for wherever the day takes you.',
    productId: 'e0841ad6-b524-5c5a-80be-36895aa545fc',
  },
  harbor: {
    picture: harbor,
    alt: 'A smiling woman with headphones, reading on her phone beside a laptop.',
    opening: 'Make yourself',
    endings: ['at home.', 'a slow morning.', 'a quiet corner.', 'comfortable.'],
    ribbon: ['To work', 'To rest', 'To gather', 'To unwind'],
    line: 'Good things for work, rest and the hours in between.',
    productId: 'e1d09785-406b-52f3-a079-64cd6945ecde',
  },
};

/** Words that rise one after another from behind an edge. */
function RisingWords({ text, from = 0 }: { text: string; from?: number }) {
  return text.split(' ').map((word, index) => (
    <span className="rising" key={word}>
      <span style={{ '--order': from + index } as CSSProperties}>{word}</span>
    </span>
  ));
}

export function PersonHero({
  slug,
  products,
}: {
  slug: string;
  products: Product[];
}) {
  const scene = SCENES[slug];
  const [turn, setTurn] = useState(0);
  const [playing, setPlaying] = useState(
    () => !window.matchMedia?.('(prefers-reduced-motion: reduce)').matches,
  );
  useEffect(() => {
    if (!playing) return;
    const timer = setInterval(
      () => setTurn((value) => value + 1),
      ENDING_STAYS,
    );
    return () => clearInterval(timer);
  }, [playing]);
  const { endings } = scene;
  const shown = turn % endings.length;
  const leaving = turn ? (turn - 1) % endings.length : -1;
  const product = products.find(({ id }) => id === scene.productId);
  return (
    <>
      <section className="person-hero">
        <div className="person-scene">
          <img src={scene.picture} alt={scene.alt} width="1672" height="941" />
          {product && (
            <Link
              className="person-product"
              to={`/${slug}/products/${product.id}`}
            >
              <span className="person-tag">
                {product.name}{' '}
                <strong>
                  <PriceDisplay
                    amount={product.price_from_minor}
                    currency={product.currency}
                  />
                </strong>
              </span>
            </Link>
          )}
        </div>
        <div className="container person-stage">
          <div className="person-words">
            <h1>
              <span className="sr-only">
                {scene.opening} {endings[0]}
              </span>
              <span aria-hidden="true">
                <RisingWords text={scene.opening} />
                <span className="person-endings">
                  {endings.map((ending, index) => (
                    <span
                      key={ending}
                      className={
                        index === shown
                          ? 'shown'
                          : index === leaving
                            ? 'leaving'
                            : ''
                      }
                    >
                      <RisingWords text={ending} from={turn ? 0 : 2} />
                    </span>
                  ))}
                </span>
              </span>
            </h1>
            <p>{scene.line}</p>
            <Link className="button" to={`/${slug}/catalogue`}>
              Shop the collection <Icon name="arrow" />
            </Link>
          </div>
        </div>
        <button
          type="button"
          className="person-pause"
          aria-label={
            playing ? 'Pause the moving text' : 'Play the moving text'
          }
          onClick={() => setPlaying((value) => !value)}
        >
          <Icon name={playing ? 'pause' : 'play'} />
        </button>
      </section>
      <div className="ribbon" aria-hidden="true">
        <p>
          {[...scene.ribbon, ...scene.ribbon].map((words, index) => (
            <span key={index}>{words}</span>
          ))}
        </p>
      </div>
    </>
  );
}
