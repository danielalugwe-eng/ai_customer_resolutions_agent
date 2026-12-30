// One set of line icons, drawn for this shop on a 24 by 24 grid. They only repeat what
// the text beside them says, so a screen reader skips them.
const DRAWINGS = {
  arrow: 'M5 12h14M13 6l6 6-6 6',
  assistant:
    'M12 3v4M7 7h10a3 3 0 0 1 3 3v6a3 3 0 0 1-3 3H7a3 3 0 0 1-3-3v-6a3 3 0 0 1 3-3zM9 11.5v2M15 11.5v2',
  bag: 'M5 8h14l1 12H4zM8.5 8V7a3.5 3.5 0 0 1 7 0v1',
  bell: 'M6 17v-6a6 6 0 0 1 12 0v6l2 2H4zM10 21.5h4',
  box: 'M12 3l8 4.5v9L12 21l-8-4.5v-9zM4 7.5l8 4.5 8-4.5M12 12v9',
  chat: 'M5 5h14a1.5 1.5 0 0 1 1.5 1.5v8A1.5 1.5 0 0 1 19 16h-7l-5 4v-4H5a1.5 1.5 0 0 1-1.5-1.5v-8A1.5 1.5 0 0 1 5 5z',
  check: 'M5 12.5l4.5 4.5L19 7.5',
  down: 'M12 5v14M6 13l6 6 6-6',
  harbor:
    'M3 8c3-3 6-3 9 0s6 3 9 0M3 14c3-3 6-3 9 0s6 3 9 0M3 20c3-3 6-3 9 0s6 3 9 0',
  juniper:
    'M12 21.5V3.5M12 9L7.5 5M12 9l4.5-4M12 14.5L6 10M12 14.5l6-4.5M12 19l-5-3.5M12 19l5-3.5',
  mail: 'M4 6h16v12H4zM4 7l8 6 8-6',
  next: 'M9.5 5.5L16 12l-6.5 6.5',
  pause: 'M9 6v12M15 6v12',
  person: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4.5 20.5a7.5 7.5 0 0 1 15 0',
  play: 'M9 6.5v11l9-5.5z',
  plus: 'M12 5v14M5 12h14',
  previous: 'M14.5 5.5L8 12l6.5 6.5',
  refund: 'M4.5 3.5V8H9M4.8 8A8.5 8.5 0 1 1 3.5 13',
  search: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM16.2 16.2l4.3 4.3',
  settings: 'M4 7h9M19 7h1M4 17h1M11 17h9M16 4.5v5M8 14.5v5',
  shield:
    'M12 3l7.5 2.8v5.7c0 4.6-3.2 7.9-7.5 9.5-4.3-1.6-7.5-4.9-7.5-9.5V5.8zM9 12l2.2 2.2L15.2 10',
  shop: 'M4.5 10.5V20h15v-9.5M3 10.5L5 4h14l2 6.5zM9.5 20v-5.5h5V20',
  staff:
    'M4.5 14v-2a7.5 7.5 0 0 1 15 0v2M4.5 13.5H7v5H5.5a1 1 0 0 1-1-1zM19.5 13.5H17v5h1.5a1 1 0 0 0 1-1zM18 18.5c0 1.7-2 2.5-4.5 2.5',
  up: 'M12 19V5M6 11l6-6 6 6',
} as const;

export type IconName = keyof typeof DRAWINGS;

export function Icon({ name }: { name: IconName }) {
  return (
    <svg className="icon" viewBox="0 0 24 24" aria-hidden="true">
      <path d={DRAWINGS[name]} />
    </svg>
  );
}

export function ShopMark({ slug }: { slug: string }) {
  return <Icon name={slug === 'juniper' ? 'juniper' : 'harbor'} />;
}

/** The first letters of a name. The name itself is always written beside it. */
export function Avatar({ name }: { name: string }) {
  const initials = name.match(/(?<![\p{L}\p{N}'’-])[\p{L}\p{N}]/gu) ?? [];
  const letters = [initials[0], ...initials.slice(1).slice(-1)].join('');
  return (
    <span className="avatar" aria-hidden="true">
      {letters.toUpperCase()}
    </span>
  );
}
