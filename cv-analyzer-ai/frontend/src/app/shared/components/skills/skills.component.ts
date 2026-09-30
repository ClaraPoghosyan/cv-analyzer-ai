import { Component, computed, input } from '@angular/core';
import { MatChipsModule } from '@angular/material/chips';
import { MatIconModule } from '@angular/material/icon';

export type SkillVariant = 'matched' | 'missing' | 'neutral';

const ICONS: Record<SkillVariant, string> = {
  matched: 'check',
  missing: 'close',
  neutral: 'label',
};

@Component({
  selector: 'app-skills',
  imports: [MatChipsModule, MatIconModule],
  templateUrl: './skills.component.html',
  styleUrl: './skills.component.scss',
})
export class SkillsComponent {
  readonly title = input.required<string>();
  readonly skills = input.required<string[]>();
  readonly variant = input<SkillVariant>('neutral');
  readonly emptyText = input('None');

  readonly icon = computed(() => ICONS[this.variant()]);
}
