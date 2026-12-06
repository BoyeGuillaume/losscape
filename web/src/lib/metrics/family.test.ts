import { describe, expect, it } from 'vitest';

import { familyMembers, familyParam, familyPattern, memberLabel } from './family.js';
import { memberText } from './family-format.js';
import { Registry, type MetricDef } from './registry.js';

const keys = ['layers/10/g', 'layers/2/g', 'layers/1/g', 'loss/cls', 'loss/box', 'other'];
const byPattern: MetricDef = { name: 'layers/{i}/g', kind: 'family', spec: {} };
const named: MetricDef = {
	name: 'Gradients',
	kind: 'family',
	spec: { pattern: 'layers/{i}/g', unit: { preset: 'percent' }, important: true }
};
const picked: MetricDef = {
	name: 'Losses',
	kind: 'family',
	spec: { members: ['loss/box', 'loss/cls', 'gone'], memberLabels: { 'loss/cls': 'classif.' } }
};

describe('a family', () => {
	it('by a pattern: its name or its own, members in order of what varies', () => {
		expect(familyPattern(byPattern)).toBe('layers/{i}/g');
		expect(familyPattern(named)).toBe('layers/{i}/g');
		expect(familyMembers(named, keys)).toEqual(['layers/1/g', 'layers/2/g', 'layers/10/g']);
		expect(memberLabel(named, 'layers/10/g')).toBe('10');
		expect(familyParam(named)).toBe('i');
	});

	it('picked one by one: in its order, those logged, with their labels', () => {
		expect(familyPattern(picked)).toBeNull();
		expect(familyMembers(picked, keys)).toEqual(['loss/box', 'loss/cls']);
		expect(memberLabel(picked, 'loss/cls')).toBe('classif.');
		expect(memberLabel(picked, 'loss/box')).toBe('loss/box');
		expect(familyParam(picked)).toBe('member');
	});

	it('passes how values read to its members, not its own name', () => {
		const registry = new Registry([{ ...named, spec: { ...named.spec, label: 'Grads' } }, picked]);
		const member = registry.describe('layers/2/g');
		expect(member.unitSpec).toEqual({ preset: 'percent' });
		expect(member.important).toBe(true);
		expect(member.label).toBeNull();
		expect(registry.describe('loss/cls').important).toBe(false);
		// A member's own setting wins.
		const own = new Registry([
			named,
			{ name: 'layers/2/g', kind: 'describe', spec: { important: false } }
		]);
		expect(own.describe('layers/2/g').important).toBe(false);
		expect(registry.family('Losses')).toBe(picked);
	});

	it('leaves hidden members out of its charts, and labels them in the unit of what varies', () => {
		const def: MetricDef = {
			name: 'pck',
			kind: 'family',
			spec: {
				pattern: 'val/pck-{k}',
				hiddenMembers: ['val/pck-8'],
				paramUnit: { preset: 'custom', suffix: 'px' }
			}
		};
		const pck = ['val/pck-4', 'val/pck-8', 'val/pck-16'];
		expect(familyMembers(def, pck)).toEqual(['val/pck-4', 'val/pck-16']);
		expect(familyMembers(def, pck, true)).toEqual(pck);
		expect(memberText(def, 'val/pck-16')).toBe('16 px');
		expect(memberText(picked, 'loss/cls')).toBe('classif.');
	});
});
