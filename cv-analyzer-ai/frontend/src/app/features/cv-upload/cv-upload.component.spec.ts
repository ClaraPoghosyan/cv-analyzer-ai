import { ComponentFixture, TestBed } from '@angular/core/testing';

import { CvUploadComponent } from './cv-upload.component';

describe('CvUploadComponent', () => {
  let fixture: ComponentFixture<CvUploadComponent>;
  let component: CvUploadComponent;
  let emitted: (File | null)[];

  beforeEach(async () => {
    await TestBed.configureTestingModule({ imports: [CvUploadComponent] }).compileComponents();
    fixture = TestBed.createComponent(CvUploadComponent);
    component = fixture.componentInstance;
    emitted = [];
    component.fileChange.subscribe((file) => emitted.push(file));
    fixture.detectChanges();
  });

  const query = (selector: string): HTMLElement | null =>
    (fixture.nativeElement as HTMLElement).querySelector(selector);

  it('shows the drop zone when no file is selected', () => {
    expect(query('.drop-zone')).not.toBeNull();
    expect(query('[data-testid="file-card"]')).toBeNull();
  });

  it('emits a valid file', () => {
    const file = new File(['%PDF-1.7'], 'cv.pdf', { type: 'application/pdf' });

    component.selectFile(file);
    fixture.detectChanges();

    expect(emitted).toEqual([file]);
    expect(query('[data-testid="upload-error"]')).toBeNull();
  });

  it('shows an error and does not emit for an invalid file type', () => {
    component.selectFile(new File(['x'], 'photo.png', { type: 'image/png' }));
    fixture.detectChanges();

    expect(emitted).toEqual([]);
    expect(query('[data-testid="upload-error"]')?.textContent).toContain('not supported');
  });

  it('shows an error for files over 10 MB', () => {
    const big = new File([new Uint8Array(10 * 1024 * 1024 + 1)], 'cv.pdf', { type: 'application/pdf' });

    component.selectFile(big);
    fixture.detectChanges();

    expect(emitted).toEqual([]);
    expect(query('[data-testid="upload-error"]')?.textContent).toContain('10 MB');
  });

  it('displays filename, size and type, and removes the file', () => {
    const file = new File([new Uint8Array(2048)], 'resume.docx', {
      type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    });
    fixture.componentRef.setInput('file', file);
    fixture.detectChanges();

    expect(query('.file-name')?.textContent).toContain('resume.docx');
    expect(query('[data-testid="file-size"]')?.textContent).toContain('2.0 KB');
    expect(query('[data-testid="file-type"]')?.textContent).toContain('Word document');

    query('[data-testid="remove-file"]')?.click();
    expect(emitted).toEqual([null]);
  });
});
