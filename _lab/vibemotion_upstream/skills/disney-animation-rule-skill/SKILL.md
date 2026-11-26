# 来源：github.com/vibe-motion/skills · disney-animation-rule-skill（2026-06-11 提交）
# 抓取自 raw.githubusercontent.com（2026-11-26）。进库去向：rules/rule_vibemotion_disney12.md（工程精炼版）

---
name: disney-animation-rule-skill
description: Apply Disney's 12 principles as practical design and engineering rules for procedural animation. Use when creating, improving, reviewing, or debugging code-driven motion in web, SVG, canvas, React, Remotion, game, UI, character, camera, or 3D scenes; especially when motion feels stiff, weightless, mechanical, unclear, or physically correct but visually weak.
---

# Disney Animation Rules for Procedural Animation

Design motion for readable intent, weight, rhythm, and personality. Treat physical simulation and interpolation as inputs, not as the final animation.

Do not force all 12 principles into every shot. Select the smallest set that fixes the perceptual problem.

## Workflow

1. Inspect the scene, code, inputs, renderer, and project constraints before changing motion.
2. State the action in one sentence: subject, intention, force, destination, and desired feeling.
3. Identify the primary action and rank all secondary actions beneath it.
4. Block semantic phases and event poses before selecting easing curves.
5. Select relevant principles from `references/twelve-principles.md`.
6. Define one deterministic state evaluator from frame or time plus explicit inputs.
7. Derive deformation, overlap, accents, and effects from primary motion or semantic events.
8. Tune timing and spacing at representative frames, then review the full motion.
9. Remove effects that hide weak posing, unclear timing, broken contacts, or poor silhouettes.

## Block the Action

Define event poses: Rest/setup → Anticipation → Commitment/launch → Passing pose → Apex/hold → Contact/impact → Overshoot → Settle/recovery.

For each phase specify: duration/ratio, position and path, velocity at boundaries, scale/rotation/pivot, contact constraints, silhouette goal, secondary-action lag, optional accent (smear/blink/particles/camera shake).

Prefer a phase table or explicit constants over one opaque easing expression.

## Build the Motion Hierarchy

1. Preserve functional constraints, contacts, bounds, and input behavior.
2. Make the primary path and timing readable with the subject rendered as a simple shape.
3. Add pose changes and deformation around force and contact events.
4. Add follow-through and overlap with controlled phase offsets.
5. Add secondary action that reinforces, never competes with, the main action.
6. Add accents only where speed, impact, or clarity justify them.

Make the primary motion work without motion blur, particles, trails, or sound.

## Engineer Deterministically

- Compute animation state as `state = f(frameOrTime, inputs, parameters)`.
- Keep evaluation independent of previous renders and render order.
- Preserve fractional frames through interpolation and derivative calculations.
- Seed procedural variation from stable identifiers; never use unseeded randomness during rendering.
- Keep contact anchors fixed during squash, stretch, recoil, or settle unless sliding is intentional.
- Preserve position and velocity continuity across phase boundaries unless a deliberate hit, cut, or snap requires discontinuity.
- Normalize thresholds and amplitudes by subject size, travel distance, viewport, or scene scale.
- Clamp exaggeration to protect legibility, geometry, and interaction constraints.

## Tune by Perception

- More distance between samples reads as more speed.
- A short preparation followed by a large spacing change reads as force.
- Closely spaced samples near an apex or decision point create emphasis.
- Fast contact followed by compression and recovery creates weight.
- Delayed extremities create flexibility and momentum.
- A clean silhouette creates clarity before detail does.
- Use asymmetry deliberately; symmetric easing on every channel reads as mechanical.

## Avoid These Defaults

- Do not use one linear progress value for every property.
- Do not add generic bounce or elastic easing without identifying the force and pivot.
- Do not apply squash and stretch continuously; concentrate it around acceleration and contact.
- Do not let secondary motion lead the primary action.
- Do not preserve physical realism at the cost of readability.
- Do not exaggerate every channel at once.
- Do not introduce stateful frame-to-frame simulation into an out-of-order renderer.
