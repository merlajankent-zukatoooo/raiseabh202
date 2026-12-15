// Both portals reuse one short-lived access token in this browser tab. A demo login
// alone cannot read or publish anything on Supabase.
(() => {
  'use strict';
  const config = window.abhSupabase;
  const host = document.getElementById('teamCalendar');
  if (!config?.url || !config.publishableKey) return;
  if (!/^https:\/\/[a-z0-9]{20}\.supabase\.co\/?$/.test(config.url) ||
      !/^sb_publishable_[\w-]+$/.test(config.publishableKey)) {
    if (host) host.textContent = 'Check Supabase public configuration.';
    return;
  }

  const base = config.url.replace(/\/$/, '');
  const sessionKey = 'abh-team:'+base;
  function readSession() {
    const data = JSON.parse(sessionStorage.getItem(sessionKey)||'null');
    if (data && data.expires_at*1000>Date.now()+5000) return data;
    sessionStorage.removeItem(sessionKey);
    return null;
  }
  async function api(path,method='GET',body,token) {
    const headers = {apikey: config.publishableKey, 'Content-Type':'application/json'};
    if (token) headers.Authorization = 'Bearer '+token;
    if (method!=='GET' && path.startsWith('/rest/')) headers.Prefer = 'return=representation';
    let response;
    try {
      response = await fetch(base+path,{
        method,headers,body:JSON.stringify(body),credentials:'omit',cache:'no-store',
        redirect:'error',signal:AbortSignal.timeout(15000),keepalive:path.startsWith('/auth/v1/logout')
      });
    } catch {
      throw Error('Cannot reach Supabase. Check your connection and whether the project is paused.');
    }
    if (!response.ok) {
      const detail = await response.json().catch(()=>({}));
      if (response.status===429) throw Error('Too many attempts. Wait a few minutes and try again.');
      if (detail.error_code==='email_not_confirmed') throw Error('Confirm your team email before signing in.');
      if (detail.error_code==='invalid_credentials' || response.status===400 && path.startsWith('/auth/'))
        throw Error('Check your team email and password. The account must exist in Supabase Authentication.');
      if (response.status===401 && !token) throw Error('Supabase rejected the project key. Check the site configuration.');
      if (response.status===401) throw Object.assign(Error('Session expired. Sign in again.'),{expired:true});
      if (response.status===404 || detail.code==='PGRST205') throw Error('Team calendar tables missing. Run supabase/setup.sql in the project SQL editor.');
      if (response.status===409) throw Error('Schedule already exists. Refresh before sharing.');
      throw Error('Supabase request failed ('+response.status+'). Check database permissions and membership.');
    }
    return response.status===204 || path.startsWith('/auth/v1/logout') ? null : response.json();
  }
  async function signIn(email,password) {
    const data=await api('/auth/v1/token?grant_type=password','POST',{email,password});
    if (!data?.user?.id || !data.access_token) throw Error('Supabase did not return a session.');
    const members=await api('/rest/v1/abh_members?select=user_id','GET',undefined,data.access_token);
    if (!members.some(m=>m.user_id===data.user.id))
      throw Error('Email verified, but this account is missing from abh_members. Ask the project owner to approve it.');
    return {access_token:data.access_token,user:{id:data.user.id},
      expires_at:data.expires_at || Math.floor(Date.now()/1000)+(data.expires_in||3600)};
  }
  function remember(data) {
    sessionStorage.setItem(sessionKey,JSON.stringify(data));
  }
  function disconnect() {
    const data=readSession();
    sessionStorage.removeItem(sessionKey);
    if (data) api('/auth/v1/logout?scope=local','POST',{},data.access_token).catch(()=>{});
  }
  if (!host) {
    window.abhTeamAuth={disconnect,login:async(email,password)=>remember(await signIn(email,password))};
    return;
  }
  const portal = host.dataset.portal;
  const endpoint = '/rest/v1/abh_schedules';
  const types = ['Event','Deadline','Travel','Activity','Follow-up','Output'];
  let session, syncing = false, busy = false, version, lastSent, timer, previous = '';
  let remote = [];
  let generation = 0;
  const deviceKey = 'abh-team-device-v1';
  const currentDevice = () => {
    if (!localStorage.getItem(deviceKey)) localStorage.setItem(deviceKey, crypto.randomUUID());
    return localStorage.getItem(deviceKey);
  };

  host.innerHTML = `
    <style>
      #teamCalendar summary{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;list-style:none}
      #teamCalendar summary::-webkit-details-marker{display:none}
      #teamCalendar summary:focus-visible{outline:3px solid #915900;outline-offset:3px}
      #teamStatus{background:#125641;color:white;border-radius:9px;padding:10px 14px;overflow-wrap:anywhere}
      #teamStatus:after{content:" ▾"}
      #teamCalendar details[open] #teamStatus:after{content:" ▴"}
      #teamLogin label{display:grid;gap:4px;flex:1 1 200px;min-width:0}
      #teamLogin input{width:100%;min-width:0;background:white;color:#103f35;padding:10px;border-radius:8px;border:1px solid #94ada1;font-size:16px}
      #teamLogin button{min-height:43px}
    </style>
    <details style="padding:12px 3%;background:#edf5ef;color:#103f35;font-size:14px">
      <summary style="cursor:pointer;font-weight:650"><span>Team calendar</span><span id="teamStatus" role="status">Sign in to Supabase</span></summary>
      <p id="teamHint">Use your Supabase team email and password here. The demo login only opens the portal.</p>
      <form id="teamLogin" method="post" style="display:flex;gap:10px;flex-wrap:wrap;align-items:end;margin-top:12px">
        <label>Team email<input class="input" type="email" autocomplete="username" required></label>
        <label>Team password<input class="input" type="password" autocomplete="current-password" required></label>
        <button class="btn primary" type="submit">Connect</button>
      </form>
      <div id="teamActions" hidden>
        <p>Team entries are read-only. Sharing publishes this portal’s schedule, including names, titles, dates, times, places and statuses. Changes sync while sharing is active in this tab. Signing out stops updates and leaves the published schedule online.</p>
        <button type="button" class="btn primary" id="teamShare">Share schedule</button>
        <button type="button" class="btn" id="teamRefresh">Refresh</button>
        <button type="button" class="btn" id="teamRemove">Unpublish my schedule</button>
        <button type="button" class="btn" id="teamExit">Disconnect</button>
      </div>
    </details>`;
  const ui = name => host.querySelector('#team'+name);
  const status = message => { ui('Status').textContent = message; };
  function display() {
    // Inline display overrides older portal form styles.
    ui('Login').style.display = session ? 'none' : 'flex';
    ui('Hint').hidden = !!session;
    ui('Actions').hidden = !session;
    ui('Share').disabled = busy || syncing || !session?.verified || session.otherDevice;
    ui('Remove').disabled = busy || !version;
    ui('Refresh').disabled = busy;
    ui('Login').querySelector('button').disabled = busy;
  }
  function reset(message) {
    const previouslyVisible = remote.length>0;
    generation++;
    clearInterval(timer);
    syncing = false;
    session = version = lastSent = undefined;
    previous = '';
    remote = [];
    ui('Login').reset();
    display();
    status(message);
    if (previouslyVisible) refreshLinkedSchedule();
  }
  async function request(path, method='GET', body, auth=session) {
    try {
      const result=await api(path,method,body,auth.access_token);
      if (session!==auth) throw Error('Disconnected.');
      return result;
    } catch(error) {
      if (error.expired && auth===session) {
        sessionStorage.removeItem(sessionKey);
        reset(error.message);
      }
      throw error;
    }
  }
  // Explicit field allowlist for both incoming records and outgoing schedules.
  function scheduleRow(row) {
    const valid = v => typeof v==='string' && /^\d{4}-\d{2}-\d{2}$/.test(v) &&
      Number.isFinite(Date.parse(v)) && new Date(v).toISOString().slice(0,10)===v;
    if (!valid(row?.start) || !valid(row.end) || row.end<row.start ||
        !types.includes(row.type) || typeof row.title!=='string') throw Error('Invalid calendar record.');
    const clean = {start:row.start, end:row.end, type:row.type};
    for (const field of ['title','owner','status','where','time','label']) {
      clean[field] = typeof row[field]==='string' ? row[field] : '';
    }
    return clean;
  }
  function localRows() {
    if (portal === 'technical') {
      if (storageError || localStorage.getItem(KEY)!==savedSnapshot) throw Error('Reload the latest local records first.');
      return scheduleItems(false).map(scheduleRow);
    }
    checkWorkspaceVersion();
    const activities = db.activity.filter(r=>!r.sample).map(r=>({
      start:r.date,end:r.date,type:'Event',title:r.title,owner:r.lead,time:r.time,
      status:r.status,label:'Project activity'
    }));
    const trips = db.travels.filter(r=>!r.sample && r.status!=='Cancelled').map(r=>({
      start:r.depart,end:r.return||r.depart,type:'Travel',title:r.orderNumber||'Travel order',
      owner:r.person,where:r.destination,status:r.status,label:'Travel order'
    }));
    return activities.concat(trips).map(scheduleRow);
  }
  const ownPath = () => endpoint+'?owner_id=eq.'+session.user.id+'&portal=eq.'+portal+'&revision=eq.'+version;
  async function update(action) {
    if (!session || busy) return;
    const active = session;
    busy = true;
    display();
    try {
      if (action==='remove' && version && confirm('Remove your published '+portal+' schedule from Supabase? Local records stay on this device.')) {
        syncing = false;
        const result = await request(ownPath(),'DELETE');
        if (result.length!==1) throw Error('Schedule changed. Refresh before removing.');
        version = lastSent = undefined;
      }
      if (action==='share' || syncing) {
        const entries = localRows();
        const serialized = JSON.stringify(entries);
        if (action==='share') {
          if (!confirm('Share all '+entries.length+' schedule entries from this portal with approved team members? This replaces your published schedule for this portal and enables automatic updates in this tab.')) return;
          syncing = true;
        }
        if (serialized!==lastSent) {
          const result = version
            ? await request(ownPath(),'PATCH',{entries,revision:crypto.randomUUID()})
            : await request(endpoint,'POST',{entries,portal,device:currentDevice()});
          if (result.length!==1) throw Error('Schedule changed elsewhere. Refresh and review before sharing again.');
          version = result[0].revision;
          lastSent = serialized;
        }
      }
      const member = await request('/rest/v1/abh_members?select=user_id');
      if (!member.some(m=>m.user_id===active.user.id)) {
        disconnect();
        reset('This account has no project membership.');
        return;
      }
      const rows = await request(endpoint+'?select=owner_id,portal,revision,device,entries&order=owner_id,portal');
      if (session!==active) return;
      active.verified = true;
      const mine = rows.find(r=>r.owner_id===active.user.id && r.portal===portal);
      if (syncing && version!==mine?.revision) throw Error('Published schedule changed. Review before sharing.');
      version = mine?.revision;
      const device = currentDevice();
      const next = rows.filter(r=>r.device!==device).flatMap(r=>r.entries.map(item=>({
        ...scheduleRow(item),cloud:true,origin:r.portal==='admin'?'Admin':'Technical'
      })));
      const signature = JSON.stringify(next);
      if (signature!==previous) {
        remote = next;
        previous = signature;
        refreshLinkedSchedule();
      }
      status((syncing?'Sharing':'Viewing')+' · '+remote.length+' team entries');
      ui('Share').textContent = mine && mine.device!==device ? 'Published from another device' : 'Share schedule';
      active.otherDevice = !!mine && mine.device!==device;
    } catch (error) {
      if (session!==active) return;
      syncing = false;
      lastSent = undefined;
      active.verified = false;
      if (remote.length) {
        remote = [];
        previous = '';
        refreshLinkedSchedule();
      }
      status('Sync paused. '+error.message);
    } finally {
      busy = false;
      display();
    }
  }
  ui('Login').onsubmit = async event => {
    event.preventDefault();
    if (busy) return;
    busy = true;
    display();
    const attempt = generation;
    const [email,password] = ui('Login').querySelectorAll('input');
    try {
      status('Connecting…');
      const data = await signIn(email.value.trim(),password.value);
      if (attempt!==generation) return;
      remember(data);
      session=data;
      ui('Login').reset();
      timer = setInterval(()=>update('refresh'),30000);
    } catch(error) {
      status(error.message);
    } finally { busy = false; display(); }
    await update('refresh');
  };
  ui('Share').onclick = ()=>update('share');
  ui('Refresh').onclick = ()=>update('refresh');
  ui('Remove').onclick = ()=>update('remove');
  ui('Exit').onclick = () => {
    disconnect();
    reset('Sign in to Supabase');
  };
  window.abhTeamRows = () => remote;
  window.addEventListener('abh-saved',()=>{if(syncing)setTimeout(()=>update('refresh'),250)});
  window.addEventListener('abh-logout',()=>ui('Exit').click());
  window.addEventListener('pagehide',()=>reset('Sign in to Supabase'));
  function reconnect() {
    if(session || !sessionStorage.getItem('abh-demo-portal-session-v1'))return;
    session=readSession();
    if (!session) return;
    status('Connecting…');
    timer=setInterval(()=>update('refresh'),30000);
    update('refresh');
  }
  window.addEventListener('pageshow',event=>{if(event.persisted)reconnect()});
  reconnect();
  if (!session && new URLSearchParams(location.search).get('team')==='1') host.querySelector('details').open=true;
  display();
})();
