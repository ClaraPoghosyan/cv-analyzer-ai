import { HttpErrorResponse } from '@angular/common/http';

import { AgentStatus, ErrorResponse } from '../models/analysis.model';

/** Normalised, user-presentable error produced by the API layer. */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly code: string,
    readonly status: number,
    readonly agentStatuses: AgentStatus[] = [],
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

const FALLBACK_MESSAGES: Record<number, string> = {
  0: 'Cannot reach the analysis server. Please make sure the backend is running and try again.',
  400: 'The request was invalid. Please check your CV file and job description.',
  413: 'The uploaded file is too large. The maximum size is 10 MB.',
  415: 'Unsupported file type. Please upload a PDF or DOCX file.',
  422: 'The CV or job description could not be processed. Please check your input.',
  429: 'The AI service is busy right now. Please wait a moment and try again.',
  500: 'Something went wrong on the server. Please try again later.',
  502: 'The AI service failed to process the request. Please try again.',
  503: 'The AI service is not available right now. Please try again later.',
  504: 'The analysis took too long. Please try again.',
};

function isErrorResponse(value: unknown): value is ErrorResponse {
  if (typeof value !== 'object' || value === null || !('error' in value)) {
    return false;
  }
  const detail = (value as { error: unknown }).error;
  return (
    typeof detail === 'object' &&
    detail !== null &&
    typeof (detail as { message?: unknown }).message === 'string' &&
    typeof (detail as { code?: unknown }).code === 'string'
  );
}

function parseBody(body: unknown): unknown {
  if (typeof body !== 'string') {
    return body;
  }
  try {
    return JSON.parse(body) as unknown;
  } catch {
    return null;
  }
}

export function fallbackMessage(status: number): string {
  return FALLBACK_MESSAGES[status] ?? 'An unexpected error occurred. Please try again.';
}

export function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) {
    return error;
  }
  if (error instanceof HttpErrorResponse) {
    const body = parseBody(error.error);
    if (isErrorResponse(body)) {
      return new ApiError(body.error.message, body.error.code, error.status, body.agent_statuses ?? []);
    }
    return new ApiError(fallbackMessage(error.status), 'http_error', error.status);
  }
  return new ApiError(fallbackMessage(500), 'unknown_error', 500);
}
