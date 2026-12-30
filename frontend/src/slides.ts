import backpack from './assets/slides/backpack.webp';
import speaker from './assets/slides/bluetooth-speaker.webp';
import towels from './assets/slides/cotton-towels.webp';
import bag from './assets/slides/crossbody-bag.webp';
import bottle from './assets/slides/water-bottle.webp';
import mouse from './assets/slides/wireless-mouse.webp';
import type { Product } from './types';

/** Silk colours: shadow, cloth and shine, then cloth and shine of the far edge. */
export type SilkColours = [string, string, string, string, string];

interface SlideDesign {
  productId: string;
  /** The approved catalogue picture without its background. */
  cutout: string;
  line: string;
  colours: SilkColours;
}

export interface Slide extends SlideDesign {
  product: Product;
}

const DESIGNS: Record<string, SlideDesign[]> = {
  juniper: [
    {
      productId: 'e0841ad6-b524-5c5a-80be-36895aa545fc',
      cutout: bag,
      line: 'Tan, with an adjustable strap.',
      colours: ['#00382a', '#008a62', '#5ff0b4', '#c99a1e', '#ffe89a'],
    },
    {
      productId: 'c353a62a-4013-5b19-8480-48f85889545a',
      cutout: mouse,
      line: 'Matte black, with a scroll wheel.',
      colours: ['#4a0d2c', '#b3265f', '#ff9ec0', '#e8742a', '#ffd29a'],
    },
    {
      productId: '7f34eef3-563f-5168-9606-97dfcd04af30',
      cutout: bottle,
      line: 'Brushed steel, with a matching lid.',
      colours: ['#1c3a0a', '#4f961e', '#cdf58a', '#e0ac1c', '#fff0a0'],
    },
  ],
  harbor: [
    {
      productId: '40fb4408-9b30-51f8-8755-78ea7ef89a24',
      cutout: backpack,
      line: 'Black, with a zipped front pocket.',
      colours: ['#5a1f08', '#c4481a', '#ffb488', '#f0a020', '#ffe6a0'],
    },
    {
      productId: 'c6ef7f6b-3c5e-5fd9-81e9-1075d804dc11',
      cutout: speaker,
      line: 'Wrapped in charcoal fabric.',
      colours: ['#5c0f1e', '#cc2b3f', '#ffa3a3', '#ff8a2b', '#ffe08f'],
    },
    {
      productId: 'fbfff62e-194d-5c81-bacd-9895effcb1b1',
      cutout: towels,
      line: 'Two towels in soft sage green.',
      colours: ['#5c3000', '#cf7d12', '#ffdc8c', '#c8371f', '#ffb08c'],
    },
  ],
};

/** A slide needs its product on sale, with a picture that is still approved. */
export function slidesFor(slug: string, products: Product[]): Slide[] {
  return (DESIGNS[slug] ?? []).flatMap((design) => {
    const product = products.find(({ id }) => id === design.productId);
    return product?.image.status === 'available'
      ? [{ ...design, product }]
      : [];
  });
}
