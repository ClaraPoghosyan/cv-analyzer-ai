import { FileSizePipe } from './file-size.pipe';

describe('FileSizePipe', () => {
  const pipe = new FileSizePipe();

  it('formats bytes into human-readable units', () => {
    expect(pipe.transform(512)).toBe('512 B');
    expect(pipe.transform(2048)).toBe('2.0 KB');
    expect(pipe.transform(5 * 1024 * 1024)).toBe('5.0 MB');
    expect(pipe.transform(150 * 1024)).toBe('150 KB');
  });

  it('returns an empty string for invalid values', () => {
    expect(pipe.transform(null)).toBe('');
    expect(pipe.transform(-1)).toBe('');
  });
});
