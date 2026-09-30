import { describeFileType, validateCvFile } from './file-validation';

function makeFile(name: string, sizeBytes: number, type: string): File {
  return new File([new Uint8Array(sizeBytes)], name, { type });
}

describe('validateCvFile', () => {
  it('accepts a PDF under the size limit', () => {
    expect(validateCvFile(makeFile('cv.pdf', 1024, 'application/pdf'))).toBeNull();
  });

  it('accepts a DOCX with an upper-case extension', () => {
    const type = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';
    expect(validateCvFile(makeFile('CV.DOCX', 1024, type))).toBeNull();
  });

  it('accepts files with an empty MIME type (validated server-side)', () => {
    expect(validateCvFile(makeFile('cv.pdf', 10, ''))).toBeNull();
  });

  it('rejects unsupported extensions', () => {
    expect(validateCvFile(makeFile('cv.txt', 10, 'text/plain'))).toContain('not supported');
    expect(validateCvFile(makeFile('cv.doc', 10, 'application/msword'))).toContain('not supported');
  });

  it('rejects a mismatched MIME type', () => {
    expect(validateCvFile(makeFile('cv.pdf', 10, 'image/png'))).toContain('does not look like');
  });

  it('rejects empty files', () => {
    expect(validateCvFile(makeFile('cv.pdf', 0, 'application/pdf'))).toContain('empty');
  });

  it('rejects files larger than the limit', () => {
    expect(validateCvFile(makeFile('cv.pdf', 2048, 'application/pdf'), 1024)).toContain('too large');
  });

  it('enforces 10 MB by default', () => {
    const tooBig = { name: 'cv.pdf', size: 10 * 1024 * 1024 + 1, type: 'application/pdf' } as File;
    expect(validateCvFile(tooBig)).toContain('10 MB');
  });

  it('describes file types', () => {
    expect(describeFileType('a.pdf')).toBe('PDF document');
    expect(describeFileType('a.docx')).toBe('Word document');
  });
});
