import { Component, ElementRef, input, output, signal, viewChild } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatTooltipModule } from '@angular/material/tooltip';

import {
  CV_ACCEPT_ATTRIBUTE,
  MAX_CV_FILE_SIZE_BYTES,
  describeFileType,
  fileExtension,
  validateCvFile,
} from '../../core/utils/file-validation';
import { FileSizePipe } from '../../shared/pipes/file-size.pipe';

@Component({
  selector: 'app-cv-upload',
  imports: [MatButtonModule, MatIconModule, MatTooltipModule, FileSizePipe],
  templateUrl: './cv-upload.component.html',
  styleUrl: './cv-upload.component.scss',
})
export class CvUploadComponent {
  readonly file = input<File | null>(null);
  readonly disabled = input(false);
  readonly fileChange = output<File | null>();

  readonly error = signal<string | null>(null);
  readonly dragging = signal(false);

  readonly accept = CV_ACCEPT_ATTRIBUTE;
  readonly maxSizeMb = MAX_CV_FILE_SIZE_BYTES / (1024 * 1024);

  private readonly fileInput = viewChild.required<ElementRef<HTMLInputElement>>('fileInput');

  openPicker(): void {
    if (!this.disabled()) {
      this.fileInput().nativeElement.click();
    }
  }

  onFileSelected(event: Event): void {
    const target = event.target as HTMLInputElement;
    const selected = target.files?.item(0) ?? null;
    if (selected) {
      this.selectFile(selected);
    }
    // Allow re-selecting the same file after removal.
    target.value = '';
  }

  onDragOver(event: DragEvent): void {
    event.preventDefault();
    if (!this.disabled()) {
      this.dragging.set(true);
    }
  }

  onDragLeave(event: DragEvent): void {
    event.preventDefault();
    this.dragging.set(false);
  }

  onDrop(event: DragEvent): void {
    event.preventDefault();
    this.dragging.set(false);
    if (this.disabled()) {
      return;
    }
    const files = event.dataTransfer?.files;
    if (!files || files.length === 0) {
      return;
    }
    if (files.length > 1) {
      this.error.set('Please upload a single CV file.');
      return;
    }
    this.selectFile(files[0]);
  }

  selectFile(file: File): void {
    const validationError = validateCvFile(file);
    this.error.set(validationError);
    if (!validationError) {
      this.fileChange.emit(file);
    }
  }

  removeFile(): void {
    this.error.set(null);
    this.fileChange.emit(null);
  }

  fileTypeLabel(file: File): string {
    return describeFileType(file.name);
  }

  fileIcon(file: File): string {
    return fileExtension(file.name) === '.pdf' ? 'picture_as_pdf' : 'description';
  }
}
