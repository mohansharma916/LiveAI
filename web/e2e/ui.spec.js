import { expect, test } from '@playwright/test';

const TWINS = { twins: [{ id: 'default', subject_name: 'Alex' }, { id: 'maya', subject_name: 'Maya' }] };

// Default: every API call is unauthorized, so no test ever reaches a real server.
test.beforeEach(async ({ page }) => {
  await page.route('**/api/**', (route) => route.fulfill({ status: 401, json: { detail: 'stub' } }));
});

async function withAccessKey(page) {
  await page.addInitScript(() => sessionStorage.setItem('liveai_control_token', 'test-key'));
  await page.route('**/api/twins', (route) => route.fulfill({ json: TWINS }));
}

async function joinDemoCall(page) {
  await page.click('#connect-btn');
  await expect(page.locator('body')).toHaveAttribute('data-call-state', 'connected', { timeout: 10_000 });
}

for (const colorScheme of ['light', 'dark']) {
  test(`buttons and control borders meet WCAG AA contrast (${colorScheme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme });
    await page.goto('/');
    const ratios = await page.evaluate(() => {
      const rgb = (c) => c.match(/[\d.]+/g).slice(0, 3).map(Number);
      const lum = (c) => {
        const [r, g, b] = rgb(c).map((v) => {
          const s = v / 255;
          return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
        });
        return 0.2126 * r + 0.7152 * g + 0.0722 * b;
      };
      const ratio = (a, b) => {
        const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
        return (hi + 0.05) / (lo + 0.05);
      };
      const panel = document.getElementById('controls-panel');
      const panelBg = getComputedStyle(panel).backgroundColor;
      const probe = (tag, className) => {
        const el = document.createElement(tag);
        el.className = className;
        el.textContent = 'x';
        panel.append(el);
        const cs = getComputedStyle(el);
        const out = { fg: cs.color, bg: cs.backgroundColor, border: cs.borderTopColor };
        el.remove();
        return out;
      };
      const primary = probe('button', 'btn-primary');
      const danger = probe('button', 'btn-danger');
      const secondary = probe('button', 'btn-secondary');
      const input = getComputedStyle(document.getElementById('caller-name'));
      return {
        primaryText: ratio(primary.fg, primary.bg),
        dangerText: ratio(danger.fg, danger.bg),
        secondaryText: ratio(secondary.fg, panelBg),
        secondaryBorder: ratio(secondary.border, panelBg),
        inputBorder: ratio(input.borderTopColor, panelBg),
      };
    });
    expect(ratios.primaryText).toBeGreaterThanOrEqual(4.5);
    expect(ratios.dangerText).toBeGreaterThanOrEqual(4.5);
    expect(ratios.secondaryText).toBeGreaterThanOrEqual(4.5);
    expect(ratios.secondaryBorder).toBeGreaterThanOrEqual(3);
    expect(ratios.inputBorder).toBeGreaterThanOrEqual(3);
  });
}

test('tablist uses roving tabindex and arrow keys', async ({ page }) => {
  await page.goto('/');
  const tabIndexes = () => page.$$eval('[role=tab]', (tabs) => tabs.map((t) => t.tabIndex));
  expect(await tabIndexes()).toEqual([0, -1]);

  await page.focus('#toggle-token-btn');
  await page.keyboard.press('Tab');
  await expect(page.locator('#tab-call')).toBeFocused();
  await page.keyboard.press('Tab'); // skips the inactive tab, lands on the panel
  await expect(page.locator('#panel-call')).toBeFocused();

  await page.focus('#tab-call');
  await page.keyboard.press('ArrowRight');
  await expect(page.locator('#tab-meet')).toBeFocused();
  await expect(page.locator('#tab-meet')).toHaveAttribute('aria-selected', 'true');
  await expect(page.locator('#panel-meet')).toBeVisible();
  expect(await tabIndexes()).toEqual([-1, 0]);
});

test('demo call hides the empty stage, shows captions and ring, and resets on leave', async ({ page }) => {
  await page.goto('/?demo=1');
  await expect(page.locator('.call-dock')).toBeHidden();
  await expect(page.locator('#empty-stage')).toBeVisible();

  await joinDemoCall(page);
  await expect(page.locator('#empty-stage')).toBeHidden();
  await expect(page.locator('.call-dock')).toBeVisible();
  await expect(page.locator('#connection-status')).toHaveText('Live · demo-room');
  await expect(page.locator('#captions')).toBeVisible();
  await expect(page.locator('#captions-live')).toContainText('I am your digital twin');
  await expect(page.locator('#twin-stage')).toHaveClass(/is-speaking/, { timeout: 8_000 }) // twin speaks every other line;

  await page.uncheck('#captions-toggle');
  await expect(page.locator('#captions')).toBeHidden();

  await page.click('#leave-btn');
  await expect(page.locator('body')).toHaveAttribute('data-call-state', 'idle');
  await expect(page.locator('#empty-stage')).toBeVisible();
  await expect(page.locator('#twin-stage')).not.toHaveClass(/is-speaking/);
});

test('mobile 390x844: no horizontal overflow and Quick Join Call above the fold', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/?demo=1');
  const overflow = () => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(await overflow()).toBe(0);
  const join = await page.locator('#connect-btn').boundingBox();
  expect(join.y + join.height).toBeLessThanOrEqual(844);

  await joinDemoCall(page);
  expect(await overflow()).toBe(0);
});

test('missing access key shows an unlock message instead of failing silently', async ({ page }) => {
  await page.goto('/');
  await expect(page.locator('#twin-access-status')).toHaveText('Enter your access key below to load your twins.');
});

test('duplicate twin name is caught before recording', async ({ page }) => {
  await withAccessKey(page);
  await page.goto('/');
  await expect(page.locator('#twin-select option')).toHaveCount(2);
  await page.click('#open-twin-studio');
  await page.fill('#twin-subject-name', 'Maya');
  await page.click('#start-rec-btn');
  await expect(page.locator('#twin-upload-status')).toContainText('"maya" already exists');
  await expect(page.locator('#stop-rec-btn')).toBeDisabled();
});

test('Twin Studio plays back the clip and resets when reopened', async ({ page }) => {
  await page.goto('/');
  await page.click('#open-twin-studio');
  await page.fill('#twin-subject-name', 'Fresh Name');
  await page.click('#start-rec-btn');
  await expect(page.locator('#stop-rec-btn')).toBeEnabled();
  await page.waitForTimeout(1200);
  await page.click('#stop-rec-btn');
  const preview = page.locator('#recorder-preview');
  await expect(preview).toHaveAttribute('src', /^blob:/);
  expect(await preview.evaluate((v) => v.controls && !v.muted)).toBe(true);
  await expect(page.locator('#start-rec-btn')).toHaveText('Re-Record Clip');

  await page.click('#close-twin-dialog');
  await page.click('#open-twin-studio');
  await expect(preview).not.toHaveAttribute('src', /.+/);
  await expect(page.locator('#start-rec-btn')).toHaveText('Start Camera & Record');
  await expect(page.locator('#rec-timer')).toHaveText('00:00');
  await expect(page.locator('#clip-summary-banner')).toBeHidden();
  await expect(page.locator('#twin-upload-status')).toHaveText('');
});

test('Twin Studio Phase 2 includes Hindi prompt and Phase 3 has its own Record Pose action', async ({ page }) => {
  await page.goto('/');
  await page.click('#open-twin-studio');
  await page.fill('#twin-subject-name', 'Rohan');

  await page.click('[data-phase="1"]');
  await expect(page.locator('#teleprompter-script')).toContainText('नमस्ते');
  await expect(page.locator('#record-phase-btn')).toBeVisible();
  await expect(page.locator('#record-phase-btn')).toContainText('Record Phase 2');

  await page.click('[data-phase="2"]');
  await expect(page.locator('#record-phase-btn')).toBeVisible();
  await expect(page.locator('#record-phase-btn')).toHaveText('Record Phase 3 (Pose Video)');

  await page.click('#record-phase-btn');
  await expect(page.locator('#stop-rec-btn')).toBeEnabled();
  await page.waitForTimeout(700);
  await page.click('#stop-rec-btn');
  await expect(page.locator('[data-phase="2"]')).toHaveClass(/is-done/);
  await expect(page.locator('#twin-upload-status')).toContainText('Phase 3 clip saved');
});
