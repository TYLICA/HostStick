/* Cloud backup settings. No cloud credentials are set or read here. */
(function () {
    let busy = false, dirty = false, loading = false;
    const endpoint = "/api/cloud-backups";
    function draw(data) {
        const node = document.getElementById("cloud-backup-section");
        if (!node) return;
        const cfg = data.settings;
        const names = new Set([...(data.remotes || []), ...(cfg.remote ? [cfg.remote] : [])]);
        const remoteOptions = [...names].map(name =>
            '<option value="' + escapeHtml(name) + '"' + (name === cfg.remote ? ' selected' : '') + '>' + escapeHtml(name) +
            (data.remotes.includes(name) ? '' : ' (not available on this computer)') + '</option>'
        ).join('');
        const history = (data.history || []).map(job =>
            '<div class="bk-row"><div class="bk-main"><strong>' + escapeHtml(job.server + ' • ' + job.file) + '</strong><small>' +
            escapeHtml(formatDateTime(job.finished_at) + ' • ' + job.message) +
            '</small></div><div class="bk-actions"><span class="status-pill">' + (job.status === "uploaded" ? "UPLOADED" : job.status === "deferred" ? "SKIPPED" : "FAILED") + '</span>' +
            (job.status === "failed" ? '<button type="button" class="secondary-button" data-cloud-upload="' + escapeHtml(job.kind) +
                '" data-cloud-server="' + escapeHtml(job.server) + '" data-cloud-file="' + escapeHtml(job.file) + '">Retry upload</button>' : '') + '</div></div>'
        ).join('');
        node.innerHTML = '<article class="panel-card"><div class="card-heading"><div><span class="eyebrow">OPTIONAL OFFSITE BACKUP</span><h3>Cloud backups</h3></div>' +
            '<span class="status-pill ' + (cfg.enabled ? '' : 'neutral') + '">' + (cfg.enabled ? 'ON' : 'OFF') + '</span></div>' +
            '<p class="muted">Free rclone support: Google Drive, OneDrive, Dropbox, other providers or an encrypted crypt remote. Cloud quota depends on your account. Local archives are kept, even if an upload fails. Cloud files are never automatically deleted.</p>' +
            (data.error ? '<p class="muted">' + escapeHtml(data.error) + '</p>' : '') +
            '<form id="cloud-backup-form"><label class="form-check"><input type="checkbox" name="enabled"' + (cfg.enabled ? ' checked' : '') + '><span>Automatically upload completed, stopped Java and Bedrock snapshots</span></label>' +
            '<div class="form-row"><label class="form-field"><span>rclone remote</span><select name="remote"><option value="">Select an account…</option>' + remoteOptions + '</select></label>' +
            '<label class="form-field"><span>Cloud folder</span><input name="folder" value="' + escapeHtml(cfg.folder) + '" maxlength="160" required></label></div>' +
            '<label class="form-field"><span>Compression (local + cloud)</span><select name="compression"><option value="compact"' +
            (cfg.compression === "compact" ? ' selected' : '') + '>Compact ZIP (DEFLATE level 9, compatible)</option><option value="maximum"' +
            (cfg.compression === "maximum" ? ' selected' : '') + '>Maximum ZIP (LZMA, slower)</option></select></label>' +
            '<p class="muted">Minecraft world data and mod files may already be compressed. Every archive is a full snapshot, not an incremental backup. For LZMA restore with HostStick or 7-Zip, not Windows Explorer. Configure your account locally using <code>rclone config</code>; then refresh here. Use a private cloud folder, preferably an rclone crypt remote, for server passwords and world data.</p>' +
            '<div class="bk-actions"><button class="primary-button" type="submit">Save cloud settings</button>' +
            '<button type="button" class="secondary-button" data-cloud-test>Test saved connection</button>' +
            '<button type="button" class="secondary-button" data-cloud-refresh>Refresh</button></div></form>' +
            '<p class="muted">For automatic backups, add a Back up task in <a href="/schedule" data-route="/schedule">Schedule</a>. A running Java server only gets a local live backup; a running Bedrock server is skipped. No server is automatically stopped to make a backup.</p>' +
            '<div class="card-heading"><h3>Recent cloud uploads</h3></div>' +
            (data.active ? '<p class="muted">Uploading: ' + escapeHtml(data.active.server + ' • ' + data.active.file) + '</p>' : '') +
            (history || '<p class="muted">No cloud uploads recorded yet.</p>') + '</article>';
    }
    async function load(force = false) {
        if (loading || busy || (dirty && !force)) return;
        const node = document.getElementById("cloud-backup-section");
        if (!node) return;
        loading = true;
        try {
            const data = await apiGet(endpoint);
            if (dirty && !force) return;
            dirty = false; draw(data);
        } catch (e) {
            node.innerHTML = '<article class="panel-card"><h3>Cloud backups</h3><p class="muted">' + escapeHtml(errText(e)) + '</p></article>';
        } finally { loading = false; }
    }
    window.loadCloudBackupSection = load;
    document.addEventListener("input", e => { if (e.target.closest("#cloud-backup-form")) dirty = true; });
    document.addEventListener("change", e => { if (e.target.closest("#cloud-backup-form")) dirty = true; });
    document.addEventListener("submit", async e => {
        if (e.target.id !== "cloud-backup-form") return;
        e.preventDefault(); if (busy) return;
        busy = true;
        const f = e.target.elements, btn = e.target.querySelector('button[type="submit"]');
        if (btn) btn.disabled = true;
        try {
            const data = await apiPost(endpoint, {enabled: f.enabled.checked, remote: f.remote.value, folder: f.folder.value, compression: f.compression.value});
            dirty = false; draw(data); toast("Cloud settings saved", data.settings.enabled ? "Automatic uploads are enabled" : "Cloud uploads are disabled");
        } catch (err) { toast("Cloud settings not saved", errText(err), "error"); }
        finally { busy = false; if (btn) btn.disabled = false; }
    });
    document.addEventListener("click", async e => {
        const button = e.target.closest("[data-cloud-test], [data-cloud-refresh], [data-cloud-upload]");
        if (!button || busy || button.disabled) return;
        if (button.hasAttribute("data-cloud-refresh")) { load(true); return; }
        busy = true; button.disabled = true;
        try {
            if (button.hasAttribute("data-cloud-test")) { const r = await apiPost(endpoint + "/test", {}); toast("Cloud connection", r.message); }
            else {
                const r = await apiPost(endpoint + "/upload", {kind: button.dataset.cloudUpload, server: button.dataset.cloudServer, file: button.dataset.cloudFile});
                if (r.status === "uploaded") toast("Cloud backup uploaded", r.file); else toast("Cloud upload failed", r.message, "error");
                if (document.getElementById("bk-list")) loadServerBackups(button.dataset.cloudServer);
                if (location.pathname === "/backups") renderBackupsPage();
            }
        } catch (err) { toast("Cloud backup", errText(err), "error"); }
        finally { busy = false; button.disabled = false; load(); }
    });
    if (location.pathname === "/backups") load();
})();
