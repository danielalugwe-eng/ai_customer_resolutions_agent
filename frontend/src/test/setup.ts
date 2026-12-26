import '@testing-library/jest-dom/vitest';
import { cleanup, configure } from '@testing-library/react';
import { afterEach, vi } from 'vitest';

afterEach(() => {
  cleanup();
  sessionStorage.clear();
  vi.unstubAllGlobals();
});

window.scrollTo = () => {};

// The first screen of a file can take over a second on a busy computer. This only waits longer:
// something that never appears still fails.
configure({ asyncUtilTimeout: 10_000 });
