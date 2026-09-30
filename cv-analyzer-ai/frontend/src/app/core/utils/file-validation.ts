export const MAX_CV_FILE_SIZE_BYTES = 10 * 1024 * 1024;

export const ALLOWED_CV_EXTENSIONS = ['.pdf', '.docx'] as const;

export const ALLOWED_CV_MIME_TYPES: readonly string[] = [
  'application/pdf',
  'application/x-pdf',
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
];

/** Value for the file input's `accept` attribute. */
export const CV_ACCEPT_ATTRIBUTE = [...ALLOWED_CV_EXTENSIONS, ...ALLOWED_CV_MIME_TYPES].join(',');

export function fileExtension(fileName: string): string {
  const index = fileName.lastIndexOf('.');
  return index >= 0 ? fileName.slice(index).toLowerCase() : '';
}

/** Returns a user-facing error message, or `null` when the file is acceptable. */
export function validateCvFile(file: File, maxSizeBytes = MAX_CV_FILE_SIZE_BYTES): string | null {
  const extension = fileExtension(file.name);
  if (!(ALLOWED_CV_EXTENSIONS as readonly string[]).includes(extension)) {
    return `"${file.name}" is not supported. Please upload a PDF or DOCX file.`;
  }
  // Some platforms report an empty or generic type; the backend verifies the file signature.
  if (file.type && file.type !== 'application/octet-stream' && !ALLOWED_CV_MIME_TYPES.includes(file.type)) {
    return `"${file.name}" does not look like a PDF or DOCX document.`;
  }
  if (file.size === 0) {
    return `"${file.name}" is empty.`;
  }
  if (file.size > maxSizeBytes) {
    const limitMb = maxSizeBytes / (1024 * 1024);
    return `"${file.name}" is too large. The maximum file size is ${limitMb} MB.`;
  }
  return null;
}

export function describeFileType(fileName: string): string {
  switch (fileExtension(fileName)) {
    case '.pdf':
      return 'PDF document';
    case '.docx':
      return 'Word document';
    default:
      return 'Unknown';
  }
}
