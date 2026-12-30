/* Alpha4: independent backup destinations; credentials stay outside the panel. */
(function () {
    let busy=false, dirty=false, loading=false, dataCache=null, listed=null;
    const endpoint="/api/cloud-backups", html=escapeHtml;
    const statusName = value => ({uploaded:"UPLOADED",partial:"PARTIAL",deferred:"SKIPPED",failed:"FAILED"})[value] || value;
    function options(target) {
        const remotes=dataCache?.remotes || [];
        const names=new Set([...remotes,...(target.remote?[target.remote]:[])]);
        return '<option value="">Select an rclone remote…</option>'+[...names].map(name=>
            '<option value="'+html(name)+'"'+(name===target.remote?' selected':'')+'>'+html(name)+
            (remotes.includes(name)?'':' (unavailable on this computer)')+'</option>').join('');
    }
    function targetRow(target,saved=true) {
        const isRestic=target.mode==="restic";
        const ready=!!dataCache?.password_ready?.[target.id];
        return '<section class="cloud-target" data-cloud-target="'+html(target.id)+'">'+
            '<div class="card-heading"><h3>Destination</h3><span class="muted">ID: <code>'+html(target.id)+'</code></span>'+
            '<button type="button" class="danger-button" data-cloud-remove="'+html(target.id)+'">Remove from settings</button></div>'+
            '<label class="form-check"><input type="checkbox" name="target-enabled"'+(target.enabled?' checked':'')+'><span>Enable this destination</span></label>'+
            '<div class="form-row"><label class="form-field"><span>Label (e.g. Google Drive)</span><input name="label" maxlength="60" value="'+html(target.label||"")+'"></label>'+
            '<label class="form-field"><span>rclone remote (cloud or local disk alias)</span><select name="remote">'+options(target)+'</select></label></div>'+
            '<div class="form-row"><label class="form-field"><span>Destination folder</span><input name="folder" value="'+html(target.folder||"HostStick")+'" maxlength="160" required></label>'+
            '<label class="form-field"><span>Backup format</span><select name="mode"><option value="zip"'+(!isRestic?' selected':'')+'>Full ZIP copy</option>'+
            '<option value="restic"'+(isRestic?' selected':'')+'>Deduplicated encrypted repository (restic)</option></select></label></div>'+
            '<div class="cloud-restic-info"'+(isRestic?'':' hidden')+'><p class="muted">Repository password: '+(ready?'configured on this computer':'not configured on this computer')+
            '. On the HostStick computer run <code>python restic-password.py '+html(target.id)+'</code>. Keep the exact password separately. Initialize a new repository once; do not initialize an existing repository when reconnecting.</p></div>'+
            '<div class="bk-actions"><button type="button" class="secondary-button" data-cloud-test="'+html(target.id)+'"'+(saved?'':' disabled')+'>Test connection</button>'+
            '<button type="button" class="secondary-button" data-cloud-init="'+html(target.id)+'"'+(isRestic?'':' hidden')+(saved?'':' disabled')+'>Initialize new repository</button>'+
            '<button type="button" class="secondary-button" data-cloud-list="'+html(target.id)+'"'+(isRestic?'':' hidden')+(saved?'':' disabled')+'>Browse snapshots</button></div></section>';
    }
    function historyHtml(history) {
        return (history||[]).map(job=>{
            const details=(job.targets||[]).map(t=>{
                let figures="";
                if (typeof t.data_added_packed==="number") {
                    figures=" • New packed data: "+formatBytes(t.data_added_packed);
                    if (typeof t.total_bytes_processed==="number") figures+=" / "+formatBytes(t.total_bytes_processed)+" logical";
                }
                return '<div class="cloud-result"><strong>'+html(t.label||t.remote||t.id)+'</strong> <span class="status-pill">'+html(statusName(t.status))+
                    '</span><small>'+html((t.mode==="restic"?"Deduplicated":"ZIP")+" • "+t.message+figures)+'</small></div>';
            }).join('');
            return '<div class="bk-row cloud-history-row"><div class="bk-main"><strong>'+html(job.server+" • "+job.file)+'</strong><small>'+
                html(formatDateTime(job.finished_at)+" • "+job.message)+'</small>'+details+'</div><div class="bk-actions"><span class="status-pill">'+html(statusName(job.status))+'</span>'+
                (["failed","partial"].includes(job.status)?'<button type="button" class="secondary-button" data-cloud-upload="'+html(job.kind)+'" data-cloud-server="'+
                    html(job.server)+'" data-cloud-file="'+html(job.file)+'">Retry destinations</button>':'')+'</div></div>';
        }).join('');
    }
    function draw(data) {
        dataCache=data;
        const node=document.getElementById("cloud-backup-section");
        if(!node)return;
        const cfg=data.settings;
        const targets=cfg.targets||[];
        node.innerHTML='<article class="panel-card"><div class="card-heading"><div><span class="eyebrow">OPTIONAL OFFSITE BACKUP</span><h3>Cloud &amp; duplicate backups</h3></div><span class="status-pill '+(cfg.enabled?'':'neutral')+'">'+
            (cfg.enabled?'ON':'OFF')+'</span></div>'+
            '<p class="detail-panel-description">Duplicate your backups across independent destinations, such as Google Drive, OneDrive and a second drive. Choose full ZIP or encrypted deduplicated snapshots separately per destination. Free tools; cloud storage quota depends on your accounts.</p>'+
            (data.error?'<p class="muted">'+html(data.error)+'</p>':'')+
            (!data.restic_installed?'<p class="muted">Restic is not installed. For deduplication install restic 0.20+ or place its official binary in HostStick/bin. ZIP backups do not require restic.</p>':'')+
            '<form id="cloud-backup-form"><label class="form-check"><input type="checkbox" name="enabled"'+(cfg.enabled?' checked':'')+
            '><span>Automatically copy completed, stopped Java and Bedrock snapshots</span></label>'+
            '<label class="form-field"><span>Local ZIP compression (also used for full-ZIP destinations)</span><select name="compression"><option value="compact"'+
            (cfg.compression==="compact"?' selected':'')+'>Compact ZIP (DEFLATE level 9, compatible)</option><option value="maximum"'+
            (cfg.compression==="maximum"?' selected':'')+'>Maximum ZIP (LZMA, slower)</option></select></label>'+
            '<div class="card-heading"><h3>Independent destinations</h3><button type="button" class="secondary-button" data-cloud-add>+ Add destination</button></div>'+
            '<div id="cloud-targets">'+targets.map(t=>targetRow(t)).join('')+'</div>'+
            '<p class="muted">Use <code>rclone config</code> to connect each account on the HostStick computer. For a second disk configure an rclone alias pointing to it. Removing a destination only changes settings: no backup is deleted. Different folders on the same account are not independent physical copies.</p>'+
            '<p class="muted">Deduplication stages raw files from the verified stopped-server ZIP, then stores only new encrypted/compressed chunks in each restic repository. The local ZIP is always kept. Extra temporary space is required for extracted files. HostStick never prunes or deletes remote snapshots automatically.</p>'+
            '<div class="bk-actions"><button class="primary-button" type="submit">Save backup destinations</button><button type="button" class="secondary-button" data-cloud-refresh>Refresh</button></div></form>'+
            '<p class="muted">Use <a href="/schedule" data-route="/schedule">Schedule</a> for recurring backup tasks. A running Java server only gets a local live backup, and a running Bedrock server is skipped. HostStick does not stop either game unexpectedly.</p>'+
            '<div id="cloud-recovery"></div><div class="card-heading"><h3>Recent backup transfers</h3></div>'+
            (data.active?'<p class="muted">Uploading: '+html(data.active.server+" • "+data.active.file+" • "+(data.active.target?.label||""))+'</p>':'')+
            (historyHtml(data.history)||'<p class="muted">No cloud uploads recorded yet.</p>')+'</article>';
        renderRecovery();
    }
    function renderRecovery(){
        const node=document.getElementById("cloud-recovery"); if(!node)return;
        if(!listed){node.innerHTML="";return;}
        node.innerHTML='<div class="cloud-target"><div class="card-heading"><h3>Encrypted snapshots · '+html(listed.target)+'</h3><button type="button" class="secondary-button" data-cloud-close-list>Close</button></div>'+
            '<p class="muted">Recover creates a NEW local ZIP. It does not replace a running server or overwrite worlds. Create the original instance on this stick first if needed.</p>'+
            (listed.snapshots.length?listed.snapshots.map(s=>'<div class="bk-row"><div class="bk-main"><strong>'+html(s.server+' • '+s.archive)+'</strong><small>'+html(s.time+' • '+s.id.slice(0,12))+
                '</small></div><button type="button" class="secondary-button" data-cloud-recover="'+html(s.id)+'" data-cloud-target-id="'+html(listed.target)+'">Recover local ZIP</button></div>').join(''):
                '<p class="muted">No HostStick snapshots found in this repository.</p>')+'</div>';
    }
    async function load(force=false){
        if(loading||busy||(dirty&&!force))return;
        const node=document.getElementById("cloud-backup-section");if(!node)return;
        loading=true;
        try{
            const data=await apiGet(endpoint);if(dirty&&!force)return;
            dirty=false;draw(data);
        }catch(e){node.innerHTML='<article class="panel-card"><h3>Cloud backups</h3><p class="muted">'+html(errText(e))+'</p></article>';}
        finally{loading=false;}
    }
    window.loadCloudBackupSection=load;
    document.addEventListener("input",e=>{if(e.target.closest("#cloud-backup-form"))dirty=true;});
    document.addEventListener("change",e=>{
        if(e.target.closest("#cloud-backup-form"))dirty=true;
        if(e.target.name==="mode"){
            const row=e.target.closest("[data-cloud-target]");if(!row)return;
            const show=e.target.value==="restic";
            row.querySelector(".cloud-restic-info").hidden=!show;
            row.querySelector("[data-cloud-init]").hidden=!show;row.querySelector("[data-cloud-list]").hidden=!show;
        }
    });
    function collect(form){
        return {enabled:form.elements.enabled.checked,compression:form.elements.compression.value,targets:[...form.querySelectorAll("[data-cloud-target]")].map(row=>{
            const get=name=>row.querySelector('[name="'+name+'"]');
            return {id:row.dataset.cloudTarget,label:get("label").value,remote:get("remote").value,folder:get("folder").value,mode:get("mode").value,enabled:get("target-enabled").checked};
        })};
    }
    document.addEventListener("submit",async e=>{
        if(e.target.id!=="cloud-backup-form")return;e.preventDefault();if(busy)return;
        busy=true;const btn=e.target.querySelector('button[type="submit"]');if(btn)btn.disabled=true;
        try{const data=await apiPost(endpoint,collect(e.target));dirty=false;listed=null;draw(data);toast("Backup destinations saved",data.settings.enabled?"Automatic uploads are enabled":"Automatic uploads are disabled");}
        catch(err){toast("Settings not saved",errText(err),"error");}
        finally{busy=false;if(btn)btn.disabled=false;}
    });
    document.addEventListener("click",async e=>{
        const button=e.target.closest("[data-cloud-test],[data-cloud-init],[data-cloud-list],[data-cloud-recover],[data-cloud-add],[data-cloud-remove],[data-cloud-close-list],[data-cloud-refresh],[data-cloud-upload]");
        if(!button||busy||button.disabled)return;
        if(button.hasAttribute("data-cloud-add")){
            const node=document.getElementById("cloud-targets");if(node.children.length>=8){toast("Maximum eight destinations","","error");return;}
            const id="dest-"+Date.now().toString(36)+"-"+Math.random().toString(36).slice(2,7);
            node.insertAdjacentHTML("beforeend",targetRow({id,label:"",remote:"",folder:"HostStick",mode:"zip",enabled:false},false));dirty=true;return;
        }
        if(button.hasAttribute("data-cloud-remove")){
            button.closest("[data-cloud-target]").remove();dirty=true;return;
        }
        if(button.hasAttribute("data-cloud-close-list")){listed=null;renderRecovery();return;}
        if(button.hasAttribute("data-cloud-refresh")){if(!dirty||confirm("Discard unsaved destination changes?"))load(true);return;}
        if(dirty){toast("Save destination settings first","","error");return;}
        busy=true;button.disabled=true;
        try{
            if(button.hasAttribute("data-cloud-test")){
                const r=await apiPost(endpoint+"/test",{target_id:button.dataset.cloudTest});toast("Backup destination",r.message);
            }else if(button.hasAttribute("data-cloud-init")){
                if(!confirm("Initialize a NEW encrypted repository at this saved destination? An existing repository is never replaced."))return;
                const r=await apiPost(endpoint+"/init",{target_id:button.dataset.cloudInit});toast("Repository",r.message);
            }else if(button.hasAttribute("data-cloud-list")){
                const r=await apiPost(endpoint+"/snapshots",{target_id:button.dataset.cloudList});listed={target:button.dataset.cloudList,snapshots:r.snapshots||[]};renderRecovery();
            }else if(button.hasAttribute("data-cloud-recover")){
                if(!confirm("Recover this encrypted snapshot to a NEW local ZIP? No running server or world will be overwritten."))return;
                const r=await apiPost(endpoint+"/recover",{target_id:button.dataset.cloudTargetId,snapshot_id:button.dataset.cloudRecover});toast("Recovered local ZIP",r.server+" • "+r.file);if(location.pathname==="/backups")renderBackupsPage();
            }else{
                const r=await apiPost(endpoint+"/upload",{kind:button.dataset.cloudUpload,server:button.dataset.cloudServer,file:button.dataset.cloudFile});
                if(r.status==="uploaded")toast("Backup destinations uploaded",r.message);else toast("Backup destination incomplete",r.message,"error");
                if(document.getElementById("bk-list"))loadServerBackups(button.dataset.cloudServer);
                if(location.pathname==="/backups")renderBackupsPage();
            }
        }catch(err){toast("Backup destination",errText(err),"error");}
        finally{busy=false;button.disabled=false;load();}
    });
    if(location.pathname==="/backups")load();
})();
