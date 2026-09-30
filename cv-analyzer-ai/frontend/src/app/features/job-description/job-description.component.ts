import { HttpClient } from '@angular/common/http';
import { Component, DestroyRef, inject, input, signal } from '@angular/core';
import { takeUntilDestroyed, toObservable, toSignal } from '@angular/core/rxjs-interop';
import { FormControl, ReactiveFormsModule } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { map, startWith, switchMap } from 'rxjs';

export const JOB_DESCRIPTION_MIN_LENGTH = 30;
export const JOB_DESCRIPTION_MAX_LENGTH = 20000;

@Component({
  selector: 'app-job-description',
  imports: [ReactiveFormsModule, MatFormFieldModule, MatInputModule, MatButtonModule, MatIconModule],
  templateUrl: './job-description.component.html',
  styleUrl: './job-description.component.scss',
})
export class JobDescriptionComponent {
  private readonly http = inject(HttpClient);
  private readonly destroyRef = inject(DestroyRef);

  readonly control = input.required<FormControl<string>>();
  readonly disabled = input(false);

  readonly minLength = JOB_DESCRIPTION_MIN_LENGTH;
  readonly maxLength = JOB_DESCRIPTION_MAX_LENGTH;
  readonly loadingSample = signal(false);
  readonly sampleError = signal<string | null>(null);

  readonly length = toSignal(
    toObservable(this.control).pipe(
      switchMap((control) => control.valueChanges.pipe(startWith(control.value))),
      map((value) => value.length),
    ),
    { initialValue: 0 },
  );

  loadSample(): void {
    this.loadingSample.set(true);
    this.sampleError.set(null);
    this.http
      .get('assets/sample-job-description.txt', { responseType: 'text' })
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (text) => {
          const control = this.control();
          control.setValue(text.trim());
          control.markAsTouched();
          this.loadingSample.set(false);
        },
        error: () => {
          this.sampleError.set('The sample job description could not be loaded.');
          this.loadingSample.set(false);
        },
      });
  }

  clear(): void {
    const control = this.control();
    control.setValue('');
    control.markAsUntouched();
  }
}
