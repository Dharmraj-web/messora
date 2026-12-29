/**
 * Messora Phase 7 Multi-Device Responsive & PWA Smoke Tests (Playwright)
 *
 * Run against a live Vite preview or dev server:
 *   cd frontend
 *   npx playwright test tests/responsive.spec.ts --reporter=list,html
 *
 * Expects seeded backend on VITE_API_BASE_URL (e.g. http://127.0.0.1:8000/api/v1).
 */
import { expect, Page, test } from '@playwright/test';

const VIEWPORTS = [
  { name: 'mobile-320', width: 320, height: 568 },
  { name: 'mobile-375', width: 375, height: 667 },
  { name: 'mobile-390', width: 390, height: 844 },
  { name: 'mobile-430', width: 430, height: 932 },
  { name: 'tablet-768', width: 768, height: 1024 },
  { name: 'laptop-1024', width: 1024, height: 768 },
  { name: 'laptop-1366', width: 1366, height: 768 },
  { name: 'desktop-1440', width: 1440, height: 900 },
  { name: 'desktop-1920', width: 1920, height: 1080 },
];

function attachErrorTracking(page: Page) {
  const consoleErrors: string[] = [];
  const pageErrors: string[] = [];
  const badApiResponses: string[] = [];

  page.on('console', (msg) => {
    if (msg.type() === 'error') {
      consoleErrors.push(msg.text());
    }
  });
  page.on('pageerror', (err) => {
    pageErrors.push(err.message);
  });
  page.on('response', (res) => {
    const url = res.url();
    if (url.includes('/api/v1/') && res.status() >= 400 && !url.includes('/auth/refresh')) {
      badApiResponses.push(`${res.status()} ${url}`);
    }
  });

  return () => {
    expect(consoleErrors, 'Console errors detected').toEqual([]);
    expect(pageErrors, 'Uncaught page errors detected').toEqual([]);
    expect(badApiResponses, 'Unexpected >=400 API responses detected').toEqual([]);
  };
}

async function assertLayoutAndTargets(page: Page, vpName: string, width: number, label: string) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth > document.documentElement.clientWidth
  );
  expect(overflow, `Horizontal overflow on ${label} (${vpName})`).toBe(false);

  const smallInputs = await page.evaluate(() => {
    return Array.from(document.querySelectorAll('input, select, textarea'))
      .filter((el) => {
        const st = window.getComputedStyle(el);
        return st.display !== 'none' && parseFloat(st.fontSize) < 16;
      })
      .map((el) => el.outerHTML.slice(0, 80));
  });
  expect(smallInputs, `Inputs < 16px on ${label} (${vpName})`).toEqual([]);

  if (width <= 430) {
    const undersizedButtons = await page.evaluate(() => {
      return Array.from(document.querySelectorAll('main button'))
        .filter((el) => {
          const st = window.getComputedStyle(el);
          const rect = el.getBoundingClientRect();
          return st.display !== 'none' && rect.width > 40 && rect.height > 0 && rect.height < 48;
        })
        .map((el) => `${el.textContent?.trim().slice(0, 24) || 'btn'} (${Math.round(el.getBoundingClientRect().height)}px)`);
    });
    expect(undersizedButtons, `Mobile buttons < 48px on ${label} (${vpName})`).toEqual([]);
  }

  await page.screenshot({
    path: `test-results/${vpName}-${label.replace(/[^a-z0-9]+/gi, '_')}.png`,
    fullPage: false,
  });
}

async function loginAs(page: Page, identifier: string, password: string) {
  await page.goto('/login');
  await page.getByPlaceholder(/email|mobile|username/i).fill(identifier);
  await page.getByPlaceholder(/password/i).fill(password);
  await page.getByRole('button', { name: /sign in|login/i }).click();
  await page.waitForTimeout(800);
}

for (const vp of VIEWPORTS) {
  test.describe(`Responsive checks @ ${vp.name} (${vp.width}x${vp.height})`, () => {
    test.use({ viewport: { width: vp.width, height: vp.height } });

    test('Public marketplace & explore have zero overflow, clean console, and mobile-safe inputs', async ({ page }) => {
      const assertClean = attachErrorTracking(page);
      for (const path of ['/', '/explore', '/compare', '/login', '/register-mess']) {
        await page.goto(path);
        await page.waitForLoadState('networkidle');
        await assertLayoutAndTargets(page, vp.name, vp.width, path === '/' ? 'home' : path);
      }
      assertClean();
    });

    test('Student meal pass & offline banner guards', async ({ page, context }) => {
      const assertClean = attachErrorTracking(page);
      await loginAs(page, 'aarav@student.in', 'Student@1234');
      await page.goto('/passes');
      await page.waitForLoadState('networkidle');
      await assertLayoutAndTargets(page, vp.name, vp.width, 'student-passes');
      assertClean();

      await context.setOffline(true);
      await page.evaluate(() => window.dispatchEvent(new Event('offline')));
      await expect(page.getByText(/offline/i).first()).toBeVisible();
      await context.setOffline(false);
    });

    test('Owner dashboard & menu layout', async ({ page }) => {
      const assertClean = attachErrorTracking(page);
      await loginAs(page, 'sai@messora.in', 'Owner@1234');
      for (const path of ['/owner/dashboard', '/owner/menu']) {
        await page.goto(path);
        await page.waitForLoadState('networkidle');
        await assertLayoutAndTargets(page, vp.name, vp.width, path);
      }
      assertClean();
    });

    test('Employee pass scanner & Super Admin approvals layout', async ({ page }) => {
      const assertClean = attachErrorTracking(page);
      await loginAs(page, 'sairam_staff', 'Staff@1234');
      await page.goto('/employee/passes');
      await page.waitForLoadState('networkidle');
      await assertLayoutAndTargets(page, vp.name, vp.width, 'employee-passes');

      await loginAs(page, 'admin@messora.in', 'Admin@1234');
      await page.goto('/admin/approvals');
      await page.waitForLoadState('networkidle');
      await assertLayoutAndTargets(page, vp.name, vp.width, 'admin-approvals');
      assertClean();
    });
  });
}
