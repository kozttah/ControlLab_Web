"""Shared Playwright actions for the real G-0C/G-0D closure assays."""


def mount_ui(harness, project, viewport=None):
    page = harness.page
    page.set_viewport_size(viewport or {"width": 1100, "height": 800})
    page.evaluate(
        """async project => {
        app.destroy();
        document.body.replaceChildren();
        if (!document.querySelector('link[data-f9-release-style]')) {
            const response = await fetch('/index.html');
            if (!response.ok) throw new Error('Cannot load release entry: ' + response.status);
            const entry = new DOMParser().parseFromString(await response.text(), 'text/html');
            const styles = Array.from(entry.querySelectorAll('link[rel~="stylesheet"][href]'));
            if (!styles.length) throw new Error('The release entry declares no stylesheets.');
            // Probe pages mount with a test project identifier, but use the same
            // ordered skin as the shipped entry. Attach handlers before insertion.
            const links = styles.map(style => {
                const url = new URL(style.getAttribute('href'), response.url);
                if (url.origin !== location.origin) throw new Error('Unexpected external stylesheet: ' + url);
                const link = document.importNode(style, true);
                link.href = url.href;
                link.dataset.f9ReleaseStyle = 'true';
                return link;
            });
            await Promise.all(links.map(link => new Promise((resolve, reject) => {
                link.onload = resolve;
                link.onerror = () => reject(new Error('Cannot load release stylesheet: ' + link.href));
                document.head.append(link);
            })));
        }
        const root=document.body.appendChild(document.createElement('div'));
        const {mountControlLabApp}=await import('/app/main.js');
        globalThis.app=mountControlLabApp(root,{project_id:project});
        await app.client.init();
    }""",
        project,
    )
    return page


def wait_committed(page):
    page.wait_for_function("""() => {
        const w=app.shell.getLqrWorkspace();
        return w.getCommittedSnapshot() !== null && !w.isPendingCommit() && !w.getPreviewState().active;
    }""")


def stored_project(page):
    return page.evaluate("""async () => {
        const w=app.shell.getLqrWorkspace();
        return app.client.exportProject(w.getProjectId());
    }""")


def without_export_time(snapshot):
    return {k: v for k, v in snapshot.items() if k != "exported_at"}
