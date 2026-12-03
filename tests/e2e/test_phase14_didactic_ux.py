"""Playwright E2E tests for Phase 14 Didactic UX, Identification promotion, and TS/PDC UI.

Covers T-PH14-01, T-PH14-03, T-PH14-04 on real browser runtime (CI Jobs E & G — Chromium/Firefox):
- Tab 1 Identification promoted out of Beta status + Phase 14 diagnostic cards (AIC/BIC, PE, residuals, train/val);
- Workspace Dock `#btn-workspace-examples` gallery modal + non-destructive `#workspace-examples-confirm-bar`
  + passive load of `examples/pendulo_pdc_setor.ctrlab`;
- `#btn-export-session-report` HTML download verified to contain no unescaped `<script>` tags;
- Tab 7 `#lmi-pathview-tracking-mode` selector and `#lmi-pathview-external-notice` passive export notice.
"""

from __future__ import annotations

from playwright.sync_api import expect


def test_phase14_identification_promotion_and_diagnostic_cards(browser_harness) -> None:
    """Tab 1 has no Beta badge and renders Phase 14 diagnostic cards after ARX estimation."""
    page = browser_harness.page

    tab_btn = page.locator('button[data-tab-id="identification"]')
    expect(tab_btn).to_be_visible()
    assert "beta" not in tab_btn.inner_text().lower()

    tab_btn.click()
    page.wait_for_function("() => app.shell.getActiveTab() === 'identification'")
    expect(page.locator("#identification-workspace-panel")).to_be_visible()

    # Load PRBS benchmark and run quick ARX estimation
    page.locator("#btn-id-load-prbs").click()
    page.wait_for_function(
        """() => {
            const tw = app.shell.getTypedWorkspace();
            return tw.getSelectedRef('dataset')?.id === 'ds-b-arx-prbs-train'
                && tw.getSelectedRef('valDataset')?.id === 'ds-b-arx-prbs-val';
        }""",
        timeout=30_000,
    )

    page.locator("#btn-id-fit-arx").click()
    expect(page.locator("#id-train-val-metrics-card")).to_be_visible(timeout=45_000)
    expect(page.locator("#id-information-criteria-card")).to_be_visible()
    expect(page.locator("#id-pe-diagnostics-card")).to_be_visible()
    expect(page.locator("#id-residual-diagnostics-card")).to_be_visible()


def test_phase14_gallery_modal_confirm_bar_and_session_report_escape(browser_harness) -> None:
    """Workspace gallery enforces non-destructive confirm bar, loads .ctrlab passively, and escapes report HTML."""
    page = browser_harness.page

    # Populate workspace first so the non-destructive confirmation bar must appear
    page.locator('button[data-tab-id="identification"]').click()
    page.locator("#btn-id-load-prbs").click()
    page.wait_for_function(
        "() => app.shell.getTypedWorkspace().listRegisteredObjects().length > 0",
        timeout=30_000,
    )

    # Open Workspace Examples gallery modal
    page.locator("#btn-workspace-examples").click()
    modal = page.locator("#workspace-examples-modal")
    expect(modal).to_be_visible()

    # Request loading pendulo_pdc_setor.ctrlab -> must trigger non-destructive confirm bar first
    pendulo_btn = page.locator("#btn-load-gallery-pendulo-ts-pdc")
    expect(pendulo_btn).to_be_visible()
    pendulo_btn.click()

    confirm_bar = page.locator("#workspace-examples-confirm-bar")
    expect(confirm_bar).to_be_visible()

    # Cancel preserves current workspace
    page.locator("#btn-workspace-examples-confirm-cancel").click()
    expect(confirm_bar).to_be_hidden()

    # Proceed loads examples/pendulo_pdc_setor.ctrlab passively
    pendulo_btn.click()
    expect(confirm_bar).to_be_visible()
    page.locator("#btn-workspace-examples-confirm-proceed").click()
    expect(modal).to_be_hidden(timeout=30_000)
    page.wait_for_function(
        "() => app.shell.getTypedWorkspace().listRegisteredObjects().length > 0",
        timeout=30_000,
    )

    # Export reproducible HTML/PDF session report and verify no unescaped <script>
    with page.expect_download() as download_info:
        page.locator("#btn-export-session-report").click()
    download = download_info.value
    assert download.suggested_filename.endswith(".html")
    report_html = download.path().read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in report_html
    assert "<script" not in report_html.lower()


def test_phase14_tab7_tracking_mode_and_passive_export_notice(browser_harness) -> None:
    """Tab 7 exposes tracking mode selector (regulation/feedforward/integral) and ADR-013 passive notice."""
    page = browser_harness.page

    page.evaluate('() => { app.shell.switchTab("optimization_lmi"); }')
    panel = page.locator("#lmi-pathview-pdc-export")
    expect(panel).to_be_visible()
    panel.locator("summary").click()

    tracking_select = page.locator("#lmi-pathview-tracking-mode")
    expect(tracking_select).to_be_visible()
    tracking_select.select_option("feedforward")
    expect(tracking_select).to_have_value("feedforward")
    tracking_select.select_option("integral")
    expect(tracking_select).to_have_value("integral")
    tracking_select.select_option("regulation")
    expect(tracking_select).to_have_value("regulation")

    notice = page.locator("#lmi-pathview-external-notice")
    expect(notice).to_be_visible()
    notice_text = notice.inner_text()
    assert "ADR-013" in notice_text
    assert "PathView 0.21.0" in notice_text
