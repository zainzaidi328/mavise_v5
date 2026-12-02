/* ═══════════════════════════════════════
   MAVISE SPA — Application Logic
   ═══════════════════════════════════════ */

// API base URL — can be overridden by:
// 1. URL parameter ?api=https://...
// 2. localStorage 'MAVISE_API_URL'
// 3. window.MAVISE_API_URL
// 4. Default '' (same-origin, when FastAPI serves both frontend & backend)
function getApiUrl() {
  if (typeof window === 'undefined') return '';
  const params = new URLSearchParams(window.location.search);
  const paramApi = params.get('api');
  if (paramApi) {
    try { localStorage.setItem('MAVISE_API_URL', paramApi.replace(/\/$/, '')); } catch (_) {}
    return paramApi.replace(/\/$/, '');
  }
  try {
    const stored = localStorage.getItem('MAVISE_API_URL');
    if (stored) return stored.replace(/\/$/, '');
  } catch (_) {}
  if (window.MAVISE_API_URL) {
    return window.MAVISE_API_URL.replace(/\/$/, '');
  }
  return '';
}

const API = getApiUrl();

function resolveUrl(url) {
  if (!url) return '';
  if (url.startsWith('http://') || url.startsWith('https://') || url.startsWith('blob:') || url.startsWith('data:')) {
    return url;
  }
  const base = API ? API : '';
  const path = url.startsWith('/') ? url : `/${url}`;
  return `${base}${path}`;
}
console.log('--- MAVISE SPA v2.3 ENGINE LOADED ---');
console.log('Face Detection & Mandatory Question Logic: ACTIVE');

// ── STATE ──
let state = {
  loggedIn: false,
  userId: null,
  username: null,
  firstName: null,
  lastName: null,
  currentPage: 'auth',
  enhancedVideoUrl: null,
  enhancedVideoUrlNoSub: null,
  subtitlesOn: true,
  videoName: null,
  subtitleUrl: null,
  enhancedMetrics: null,
  inputSpecUrl: null,
  outputSpecUrl: null,
  selectedFaceIndex: 0,
  actionMode: 'enhance',  // 'enhance' or 'enhance_selected'
  faceSelected: false,
};

// ── DOM REFS ──
const $ = (s) => document.querySelector(s);
const $$ = (s) => document.querySelectorAll(s);

// ── TOAST ──
function showToast(msg, duration = 3000) {
  const t = $('#toast');
  t.textContent = msg;
  t.classList.add('show');
  setTimeout(() => t.classList.remove('show'), duration);
}

// ── PAGE NAVIGATION ──
function navigateTo(page) {
  state.currentPage = page;
  $$('.page').forEach(p => p.classList.remove('active'));
  const target = $(`#page-${page}`);
  if (target) target.classList.add('active');

  // Nav link active states
  $$('.nav-link[data-page]').forEach(l => {
    l.classList.toggle('active', l.dataset.page === page);
  });

  // Show/hide nav and footer
  const nav = $('#main-nav');
  const footer = $('#main-footer');
  if (page === 'auth') {
    nav.style.display = 'none';
    footer.style.display = 'block';
  } else {
    nav.style.display = 'flex';
    footer.style.display = 'block';
  }

  // Load page data
  if (page === 'dashboard') loadDashboard();
  if (page === 'saved') loadSavedVideos();

  window.scrollTo({ top: 0, behavior: 'smooth' });
}

// ── AUTH ──
$('#show-signup-btn').addEventListener('click', () => {
  $('#login-form').style.display = 'none';
  $('#signup-form').style.display = 'block';
  $('#login-error').style.display = 'none';
});

$('#show-login-btn').addEventListener('click', () => {
  $('#signup-form').style.display = 'none';
  $('#login-form').style.display = 'block';
  $('#signup-error').style.display = 'none';
  $('#signup-success').style.display = 'none';
});

$('#login-btn').addEventListener('click', async () => {
  const email = $('#login-email').value.trim();
  const pass = $('#login-pass').value;
  if (!email || !pass) { showError('login-error', 'Please fill in all fields.'); return; }
  try {
    const res = await fetch(`${API}/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: email, password: pass }),
    });
    const data = await res.json();
    if (res.ok && data.user_id) {
      state.loggedIn = true;
      state.userId = data.user_id;
      state.username = data.username || email;
      state.firstName = data.first_name || '';
      state.lastName = data.last_name || '';
      
      const fullName = `${state.firstName} ${state.lastName}`.trim() || state.username;
      $('#nav-username').textContent = fullName;
      setDashboardWelcome();

      showToast('Signed in successfully');
      navigateTo('dashboard');
    } else {
      showError('login-error', data.detail || 'Invalid email or password');
    }
  } catch (e) {
    if (!API && window.location.hostname !== 'localhost' && window.location.hostname !== '127.0.0.1') {
      showError('login-error', 'Cannot reach server: Frontend is deployed separately, but no backend API URL is configured. Open "⚙️ Server Connection Settings" below to set your backend URL.');
      const panel = $('#server-settings-panel');
      if (panel) panel.style.display = 'block';
    } else {
      showError('login-error', `Cannot reach server${API ? ' at ' + API : ''}. Please ensure your backend is running.`);
    }
  }
});

$('#login-pass').addEventListener('keydown', (e) => {
  if (e.key === 'Enter') $('#login-btn').click();
});

$('#signup-btn').addEventListener('click', async () => {
  const firstName = $('#signup-first-name').value.trim();
  const lastName = $('#signup-last-name').value.trim();
  const email = $('#signup-email').value.trim();
  const pass = $('#signup-pass').value;
  const confirmPass = $('#signup-confirm-pass').value;
  
  if (!firstName || !lastName || !email || !pass || !confirmPass) {
    showError('signup-error', 'Please fill in all fields.');
    return;
  }
  
  if (pass !== confirmPass) {
    showError('signup-error', 'Passwords do not match.');
    return;
  }
  
  try {
    const res = await fetch(`${API}/auth/signup`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ 
        first_name: firstName, 
        last_name: lastName, 
        email: email, 
        password: pass 
      }),
    });
    const data = await res.json();
    if (res.ok && data.success) {
      $('#signup-error').style.display = 'none';
      const s = $('#signup-success');
      s.textContent = 'Account created! You can now sign in.';
      s.style.display = 'block';
      
      $('#login-email').value = email;
      
      setTimeout(() => {
        $('#signup-form').style.display = 'none';
        $('#login-form').style.display = 'block';
        s.style.display = 'none';
      }, 1500);
    } else {
      showError('signup-error', data.detail || 'Email already exists');
    }
  } catch (e) {
    if (!API && window.location.hostname !== 'localhost' && window.location.hostname !== '127.0.0.1') {
      showError('signup-error', 'Cannot reach server: Frontend is deployed separately, but no backend API URL is configured. Open "⚙️ Server Connection Settings" below to set your backend URL.');
      const panel = $('#server-settings-panel');
      if (panel) panel.style.display = 'block';
    } else {
      showError('signup-error', `Cannot reach server${API ? ' at ' + API : ''}. Please ensure your backend is running.`);
    }
  }
});

$('#signup-pass').addEventListener('keydown', (e) => {
  if (e.key === 'Enter') $('#signup-btn').click();
});

$('#signup-confirm-pass').addEventListener('keydown', (e) => {
  if (e.key === 'Enter') $('#signup-btn').click();
});

$('#nav-logout').addEventListener('click', () => {
  state.loggedIn = false;
  state.userId = null;
  state.username = null;
  state.firstName = null;
  state.lastName = null;
  $('#nav-username').textContent = '';
  navigateTo('auth');
  showToast('Signed out');
});

function showError(id, msg) {
  const el = $(`#${id}`);
  el.textContent = msg;
  el.style.display = 'block';
}

// ── NAV LINKS ──
$$('.nav-link[data-page]').forEach(link => {
  link.addEventListener('click', () => navigateTo(link.dataset.page));
});
$$('.footer-link[data-page]').forEach(link => {
  link.addEventListener('click', (e) => {
    e.preventDefault();
    if (state.loggedIn) navigateTo(link.dataset.page);
  });
});

// ── DASHBOARD ──
let activityChart = null;

// Set the big dashboard title to "Welcome {username}" across all echo layers.
function setDashboardWelcome() {
  const name = (state.firstName || '').trim() || state.username || 'there';
  const titleEl = $('#dashboard-title');
  if (titleEl) {
    titleEl.querySelectorAll('span').forEach(s => { s.textContent = `Welcome, ${name}`; });
  }
}

async function loadDashboard() {
  setDashboardWelcome();
  try {
    const res = await fetch(`${API}/user/stats?user_id=${state.userId}`);
    const data = await res.json();
    $('#stat-total').textContent = data.total || 0;

    // Chart
    if (data.timeline && data.timeline.length > 0) {
      const labels = data.timeline.map(t => t[0]);
      const values = data.timeline.map(t => t[1]);
      renderChart(labels, values);
    } else {
      renderChart([], []);
    }

    // Recent
    const recentEl = $('#recent-activity');
    if (data.recent && data.recent.length > 0) {
      recentEl.innerHTML = data.recent.map(v => {
        const name = v[0].length > 22 ? v[0].substring(0, 19) + '…' : v[0];
        const date = v[1].split(' ')[0] || v[1];
        return `<div class="activity-item"><div class="activity-name">${name}</div><div class="activity-date">${date}</div></div>`;
      }).join('');
    } else {
      recentEl.innerHTML = '<div class="msg-info">No recent activity yet.</div>';
    }
  } catch (e) {
    console.error('Dashboard load error:', e);
  }
}

function renderChart(labels, values) {
  const ctx = $('#activity-chart');
  if (activityChart) activityChart.destroy();

  if (labels.length === 0) {
    activityChart = new Chart(ctx, {
      type: 'line',
      data: { labels: ['No data'], datasets: [{ data: [0], borderColor: '#d9d9d9', backgroundColor: 'rgba(17,17,17,0.03)', fill: true }] },
      options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } } }
    });
    return;
  }

  activityChart = new Chart(ctx, {
    type: 'line',
    data: {
      labels,
      datasets: [{
        label: 'Videos Enhanced',
        data: values,
        borderColor: '#111111',
        borderWidth: 2,
        backgroundColor: 'rgba(17,17,17,0.06)',
        fill: true,
        tension: 0.35,
        pointBackgroundColor: '#111111',
        pointRadius: 4,
        pointHoverRadius: 6,
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { grid: { display: false }, ticks: { font: { family: 'Satoshi', size: 11 }, color: '#838282' } },
        y: { grid: { color: 'rgba(17,17,17,0.06)' }, ticks: { font: { family: 'Satoshi', size: 11 }, color: '#838282', stepSize: 1 } }
      }
    }
  });
}

// ── STUDIO: FILE UPLOADS ──
// ── STATS AND EVENT REGISTRY ──
let faceDetectionStatus = 'idle'; // 'idle', 'loading', 'done', 'error'
let detectedFaces = [];

$('#video-input').addEventListener('change', (e) => {
  videoFile = e.target.files[0];
  if (videoFile) {
    $('#video-preview').style.display = 'block';
    $('#preview-player').src = URL.createObjectURL(videoFile);
    $('#video-filename').textContent = videoFile.name;
    
    // Reset action choice UI
    $('#action-choice-section').style.display = 'block';
    $('#btn-choice-enhance').style.background = 'transparent';
    $('#btn-choice-enhance').style.color = 'var(--ink)';
    $('#btn-choice-enhance-selected').style.background = 'transparent';
    $('#btn-choice-enhance-selected').style.color = 'var(--ink)';
    
    // Hide speaker list
    $('#face-selection-section').style.display = 'none';
    state.faceSelected = false;
    state.selectedFaceIndex = 0;
    $('#enhance-btn').disabled = true;
    
    detectFaces();
  }
});

$('#remove-video-btn').addEventListener('click', () => {
  videoFile = null;
  $('#video-input').value = '';
  $('#video-preview').style.display = 'none';
  $('#preview-player').src = '';
  $('#action-choice-section').style.display = 'none';
  $('#face-selection-section').style.display = 'none';
  $('#output-result').style.display = 'none';
  $('#stats-card').style.display = 'none';
  $('#compare-card').style.display = 'none';
  $('#spec-card').style.display = 'none';
  $('#compare-spec-card').style.display = 'none';
  state.actionMode = 'enhance';
  state.selectedFaceIndex = 0;
  state.faceSelected = false;
  detectedFaces = [];
  faceDetectionStatus = 'idle';
  $('#enhance-btn').disabled = true;
  showToast('Video removed');
});

// Shared audio variable definition
let audioFile = null;

// Drag & drop for video
const vz = $('#video-upload-zone');
vz.addEventListener('dragover', (e) => { e.preventDefault(); vz.classList.add('dragover'); });
vz.addEventListener('dragleave', () => vz.classList.remove('dragover'));
vz.addEventListener('drop', (e) => {
  e.preventDefault(); vz.classList.remove('dragover');
  if (e.dataTransfer.files[0]) {
    videoFile = e.dataTransfer.files[0];
    $('#video-preview').style.display = 'block';
    $('#preview-player').src = URL.createObjectURL(videoFile);
    $('#video-filename').textContent = videoFile.name;
    
    // Reset action choice UI
    $('#action-choice-section').style.display = 'block';
    $('#btn-choice-enhance').style.background = 'transparent';
    $('#btn-choice-enhance').style.color = 'var(--ink)';
    $('#btn-choice-enhance-selected').style.background = 'transparent';
    $('#btn-choice-enhance-selected').style.color = 'var(--ink)';
    
    // Hide speaker list
    $('#face-selection-section').style.display = 'none';
    state.faceSelected = false;
    state.selectedFaceIndex = 0;
    $('#enhance-btn').disabled = true;
    
    detectFaces();
  }
});

$('#audio-input').addEventListener('change', (e) => {
  audioFile = e.target.files[0];
  if (audioFile) {
    $('#audio-filename').textContent = `Audio: ${audioFile.name}`;
  }
});

// ── MODE TOGGLE (Upload / Camera) ──
let camStream = null;
let mediaRecorder = null;
let recordedChunks = [];
let camTimerInterval = null;
let camSeconds = 0;

$('#mode-upload').addEventListener('click', () => {
  $('#upload-mode').style.display = 'block';
  $('#camera-mode').style.display = 'none';
  $('#mode-upload').style.background = 'var(--ink)';
  $('#mode-upload').style.color = 'var(--bg)';
  $('#mode-camera').style.background = 'transparent';
  $('#mode-camera').style.color = 'var(--gray1)';
  stopCamStream();
});

$('#mode-camera').addEventListener('click', async () => {
  $('#upload-mode').style.display = 'none';
  $('#camera-mode').style.display = 'block';
  $('#mode-camera').style.background = 'var(--ink)';
  $('#mode-camera').style.color = 'var(--bg)';
  $('#mode-upload').style.background = 'transparent';
  $('#mode-upload').style.color = 'var(--gray1)';
  await startCamStream();
});

async function startCamStream() {
  try {
    camStream = await navigator.mediaDevices.getUserMedia({ video: true, audio: true });
    $('#cam-live').srcObject = camStream;
    $('#cam-live').style.display = 'block';
    $('#cam-playback').style.display = 'none';
    $('#cam-start-btn').style.display = '';
    $('#cam-stop-btn').style.display = 'none';
    $('#cam-retake-btn').style.display = 'none';
    $('#cam-recording-badge').style.display = 'none';
    $('#cam-timer').style.display = 'none';
  } catch (e) {
    showToast('Camera access denied or unavailable');
  }
}

function stopCamStream() {
  if (camStream) {
    camStream.getTracks().forEach(t => t.stop());
    camStream = null;
  }
  $('#cam-live').srcObject = null;
  clearInterval(camTimerInterval);
}

// Start Recording
$('#cam-start-btn').addEventListener('click', () => {
  if (!camStream) return;
  recordedChunks = [];
  mediaRecorder = new MediaRecorder(camStream, { mimeType: 'video/webm;codecs=vp9,opus' });
  mediaRecorder.ondataavailable = (e) => { if (e.data.size > 0) recordedChunks.push(e.data); };
  mediaRecorder.onstop = onRecordingDone;
  mediaRecorder.start();

  // UI
  $('#cam-start-btn').style.display = 'none';
  $('#cam-stop-btn').style.display = '';
  $('#cam-recording-badge').style.display = 'block';
  $('#cam-timer').style.display = 'block';
  camSeconds = 0;
  $('#cam-timer').textContent = '00:00';
  camTimerInterval = setInterval(() => {
    camSeconds++;
    const m = String(Math.floor(camSeconds / 60)).padStart(2, '0');
    const s = String(camSeconds % 60).padStart(2, '0');
    $('#cam-timer').textContent = `${m}:${s}`;
  }, 1000);
});

// Stop Recording
$('#cam-stop-btn').addEventListener('click', () => {
  if (mediaRecorder && mediaRecorder.state !== 'inactive') {
    mediaRecorder.stop();
  }
  clearInterval(camTimerInterval);
  $('#cam-stop-btn').style.display = 'none';
  $('#cam-recording-badge').style.display = 'none';
  $('#cam-timer').style.display = 'none';
});

function onRecordingDone() {
  const blob = new Blob(recordedChunks, { type: 'video/webm' });
  const url = URL.createObjectURL(blob);

  // Show recorded playback
  $('#cam-live').style.display = 'none';
  $('#cam-playback').style.display = 'block';
  $('#cam-recorded').src = url;
  const m = String(Math.floor(camSeconds / 60)).padStart(2, '0');
  const s = String(camSeconds % 60).padStart(2, '0');
  $('#cam-rec-info').textContent = `Recorded — ${m}:${s}`;

  // Show retake button
  $('#cam-retake-btn').style.display = '';
  $('#cam-start-btn').style.display = 'none';

  // Set as videoFile for enhance
  const timestamp = new Date().toISOString().replace(/[:.]/g, '-');
  videoFile = new File([blob], `recording_${timestamp}.webm`, { type: 'video/webm' });
  
  // Reset action choice UI
  $('#action-choice-section').style.display = 'block';
  $('#btn-choice-enhance').style.background = 'transparent';
  $('#btn-choice-enhance').style.color = 'var(--ink)';
  $('#btn-choice-enhance-selected').style.background = 'transparent';
  $('#btn-choice-enhance-selected').style.color = 'var(--ink)';
  
  // Hide speaker list
  $('#face-selection-section').style.display = 'none';
  state.faceSelected = false;
  state.selectedFaceIndex = 0;
  $('#enhance-btn').disabled = true;

  // Stop the live stream
  stopCamStream();
  showToast('Recording ready. Choose Enhance anyway or Mute specific speaker.');
  detectFaces();
}

// Retake
$('#cam-retake-btn').addEventListener('click', async () => {
  videoFile = null;
  $('#enhance-btn').disabled = true;
  $('#cam-playback').style.display = 'none';
  $('#cam-retake-btn').style.display = 'none';
  $('#action-choice-section').style.display = 'none';
  $('#face-selection-section').style.display = 'none';
  $('#output-result').style.display = 'none';
  $('#stats-card').style.display = 'none';
  $('#compare-card').style.display = 'none';
  $('#spec-card').style.display = 'none';
  $('#compare-spec-card').style.display = 'none';
  state.actionMode = 'enhance';
  state.selectedFaceIndex = 0;
  state.faceSelected = false;
  detectedFaces = [];
  faceDetectionStatus = 'idle';
  await startCamStream();
});

async function detectFaces() {
  if (!videoFile) return;

  faceDetectionStatus = 'loading';
  const container = $('#face-thumbnails-container');
  const statusEl = $('#selection-status');
  const enhanceBtn = $('#enhance-btn');
  
  statusEl.style.display = 'inline-block';
  statusEl.textContent = '🔍 Detecting speakers in your video...';
  statusEl.style.background = 'var(--gray3)';
  statusEl.style.color = 'var(--ink)';
  
  if (state.actionMode === 'enhance_selected') {
    enhanceBtn.disabled = true;
  }
  
  container.innerHTML = `
    <div style="display:flex;align-items:center;justify-content:center;width:100%;height:100px;border:1px dashed var(--border);border-radius:var(--radius-sm);">
      <div class="badge badge-pulse" style="background:transparent;color:var(--gray1);">Processing frames...</div>
    </div>`;
  
  const formData = new FormData();
  formData.append('video', videoFile);

  try {
    const res = await fetch(`${API}/detect-faces`, {
      method: 'POST',
      body: formData,
    });
    
    if (!res.ok) throw new Error('Backend detection failed');
    
    const data = await res.json();
    faceDetectionStatus = 'done';
    detectedFaces = data.faces || [];
    
    renderFaces();
  } catch (e) {
    console.error('Detection error:', e);
    faceDetectionStatus = 'error';
    container.innerHTML = '<div class="msg-info" style="padding:1.5rem;width:100%;color:var(--red);">Face detection service unavailable.</div>';
    statusEl.textContent = '✓ Proceeding with default settings';
    state.selectedFaceIndex = 0;
    if (state.actionMode === 'enhance_selected') {
      enhanceBtn.disabled = false;
    }
  }
}

function renderFaces() {
  const container = $('#face-thumbnails-container');
  const statusEl = $('#selection-status');
  const enhanceBtn = $('#enhance-btn');

  if (detectedFaces && detectedFaces.length > 0) {
    if (detectedFaces.length === 1) {
      // AUTOMATIC SELECTION for single speaker
      container.innerHTML = `
        <div class="face-thumb-wrapper selected" style="text-align:center;flex-shrink:0;">
          <img src="data:image/jpeg;base64,${detectedFaces[0]}" class="face-thumb selected" data-index="0" title="Speaker 1">
          <div style="font-size:0.7rem;margin-top:0.5rem;color:var(--ink);font-weight:700;">Speaker 1</div>
        </div>`;
      
      state.selectedFaceIndex = 0;
      state.faceSelected = true;
      statusEl.textContent = '✓ Single speaker detected and selected.';
      statusEl.style.background = 'var(--emerald)';
      statusEl.style.color = 'white';
      
      if (state.actionMode === 'enhance_selected') {
        enhanceBtn.disabled = false;
      }
      showToast('Speaker identified.');
    } else {
      // MULTIPLE SPEAKERS: Show faces and ask the user to pick one
      container.innerHTML = detectedFaces.map((base64, idx) => {
        const isSelected = state.selectedFaceIndex === idx && state.faceSelected;
        return `
          <div class="face-thumb-wrapper" style="text-align:center;flex-shrink:0;">
            <img src="data:image/jpeg;base64,${base64}" class="face-thumb ${isSelected ? 'selected' : ''}" data-index="${idx}" title="Speaker ${idx + 1}">
            <div style="font-size:0.7rem;margin-top:0.5rem;color:var(--ink);font-weight:700;">Speaker ${idx+1}</div>
          </div>`;
      }).join('');

      if (state.faceSelected) {
        statusEl.textContent = `✓ Speaker ${state.selectedFaceIndex + 1} Selected.`;
        statusEl.style.background = 'var(--emerald)';
        statusEl.style.color = 'white';
        if (state.actionMode === 'enhance_selected') {
          enhanceBtn.disabled = false;
        }
      } else {
        statusEl.textContent = '👉 PLEASE SELECT A SPEAKER ABOVE TO ENHANCE';
        statusEl.style.background = 'var(--echo2)';
        statusEl.style.color = 'var(--ink)';
        if (state.actionMode === 'enhance_selected') {
          enhanceBtn.disabled = true;
        }
      }

      // Add click listeners
      $$('.face-thumb').forEach(img => {
        img.addEventListener('click', () => {
          $$('.face-thumb').forEach(f => f.classList.remove('selected'));
          img.classList.add('selected');
          state.selectedFaceIndex = parseInt(img.dataset.index);
          state.faceSelected = true;
          
          statusEl.textContent = `✓ Speaker ${state.selectedFaceIndex + 1} Selected.`;
          statusEl.style.background = 'var(--emerald)';
          statusEl.style.color = 'white';
          
          if (state.actionMode === 'enhance_selected') {
            enhanceBtn.disabled = false;
          }
          showToast(`Speaker ${state.selectedFaceIndex + 1} selected.`);
        });
      });
    }
  } else {
    // Fallback if no faces found
    container.innerHTML = '<div class="msg-info" style="padding:1.5rem;width:100%;">No distinct faces found in the first few seconds. We will use the default center crop.</div>';
    statusEl.textContent = '✓ Default Mode Enabled';
    statusEl.style.background = 'var(--gray3)';
    state.selectedFaceIndex = 0;
    if (state.actionMode === 'enhance_selected') {
      enhanceBtn.disabled = false;
    }
  }
}

// ── ACTION MODE CHOICE HANDLERS ──
$('#btn-choice-enhance').addEventListener('click', () => {
  state.actionMode = 'enhance';
  state.selectedFaceIndex = 0;
  
  // Set Choice Styles (Lux brut styling toggled)
  $('#btn-choice-enhance').style.background = 'var(--ink)';
  $('#btn-choice-enhance').style.color = 'var(--bg)';
  $('#btn-choice-enhance-selected').style.background = 'transparent';
  $('#btn-choice-enhance-selected').style.color = 'var(--ink)';
  
  // Hide face selection
  $('#face-selection-section').style.display = 'none';
  
  // Update main button
  $('#enhance-btn-text').textContent = 'Enhance Speech';
  $('#enhance-btn').disabled = false;
  
  showToast('Mode: Enhance Speech');
});

$('#btn-choice-enhance-selected').addEventListener('click', () => {
  state.actionMode = 'enhance_selected';
  
  // Set Choice Styles
  $('#btn-choice-enhance-selected').style.background = 'var(--ink)';
  $('#btn-choice-enhance-selected').style.color = 'var(--bg)';
  $('#btn-choice-enhance').style.background = 'transparent';
  $('#btn-choice-enhance').style.color = 'var(--ink)';
  
  // Show face selection
  $('#face-selection-section').style.display = 'block';
  
  // Update main button
  $('#enhance-btn-text').textContent = 'Enhance Speaker';
  
  // Handle enhance button state based on face detection and selection
  if (faceDetectionStatus === 'loading') {
    $('#enhance-btn').disabled = true;
    $('#selection-status').textContent = '🔍 Detecting speakers in your video...';
    $('#selection-status').style.background = 'var(--gray3)';
    $('#selection-status').style.color = 'var(--ink)';
  } else if (faceDetectionStatus === 'done' || faceDetectionStatus === 'error') {
    renderFaces();
  }
  
  showToast('Mode: Enhance Specific Speaker');
});

// ── STUDIO: ENHANCE ──
$('#enhance-btn').addEventListener('click', async () => {
  if (!videoFile) return;

  // Show progress
  $('#output-placeholder').style.display = 'none';
  $('#output-result').style.display = 'none';
  $('#stats-card').style.display = 'none';
  $('#compare-card').style.display = 'none';
  $('#spec-card').style.display = 'none';
  $('#compare-spec-card').style.display = 'none';
  state.inputSpecUrl = null;
  state.outputSpecUrl = null;
  $('#output-progress').style.display = 'block';

  const fill = $('#progress-fill');
  const status = $('#progress-status');

  fill.style.width = '15%';
  status.textContent = 'Preparing files and initializing AI...';
  console.log('Enhance started with video:', videoFile.name);

  const formData = new FormData();
  formData.append('video', videoFile);
  if (audioFile) formData.append('audio', audioFile);
  formData.append('face_index', state.selectedFaceIndex);
  formData.append('mode', state.actionMode);
  formData.append('post_denoise', 1); // MAVISE + DeepFilterNet post-denoise stage
  console.log(`[ENHANCE] mode=${state.actionMode}, face_index=${state.selectedFaceIndex}`);

  // 10-minute timeout — AI inference + FFmpeg + Whisper can take a while
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 600000);

  try {
    fill.style.width = '30%';
    status.textContent = 'Processing audio-visual features… (this may take a few minutes)';

    const res = await fetch(`${API}/enhance`, {
      method: 'POST',
      body: formData,
      signal: controller.signal,
    });
    clearTimeout(timeoutId);

    fill.style.width = '80%';
    status.textContent = 'Finalizing output…';

    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.error || 'Server error');
    }
    
    console.log('--- METRICS DEBUG ---');
    console.log('Data received:', data);
    console.log('Metrics object:', data.metrics);
    
    state.enhancedVideoUrl = data.video_url;
    state.enhancedVideoUrlNoSub = data.video_url_nosub || null;
    state.subtitlesOn = true;
    state.subtitleUrl = data.subtitle_url;
    state.inputSpecUrl = data.input_spec_url;
    state.outputSpecUrl = data.output_spec_url;
    const hasValidMetrics = data.metrics && 
                           data.metrics.input && 
                           data.metrics.input.pesq !== null && 
                           data.metrics.input.stoi !== null &&
                           data.metrics.output &&
                           data.metrics.output.pesq !== null &&
                           data.metrics.output.stoi !== null;
    state.enhancedMetrics = hasValidMetrics ? data.metrics : null;
    state.videoName = videoFile.name;

    fill.style.width = '100%';
    status.textContent = 'Enhancement complete.';

    setTimeout(() => {
      $('#output-progress').style.display = 'none';
      showResult();
    }, 600);

    showToast('Enhancement complete!');

  } catch (e) {
    clearTimeout(timeoutId);
    fill.style.width = '0%';
    status.textContent = '';
    $('#output-progress').style.display = 'none';
    $('#output-placeholder').style.display = 'block';
    $('#output-placeholder').className = 'msg-error';
    if (e.name === 'AbortError') {
      $('#output-placeholder').textContent = 'Error: Request timed out. The video may be too long. Try a shorter clip.';
    } else {
      $('#output-placeholder').textContent = `Error: ${e.message}. Check that the server is running.`;
    }
  }
});

function showResult() {
  console.log('Rendering results...');
  try {
    const resultDiv = $('#output-result');
    if (!resultDiv) throw new Error('output-result element missing');
    resultDiv.style.display = 'block';

    const player = $('#result-player');
    if (player) {
      // Always start with the subtitled (burned-in) version.
      state.subtitlesOn = true;
      player.src = resolveUrl(state.enhancedVideoUrl);
      player.load();

      // Subtitles are burned into the video by the backend; no <track> needed.
      player.querySelectorAll('track').forEach(t => t.remove());
    }

    // Subtitle toggle button — swaps between burned-in and subtitle-free versions.
    const subBtn = $('#subtitle-toggle-btn');
    if (subBtn) {
      // Only usable if the backend produced a no-subtitle version.
      const hasNoSub = !!state.enhancedVideoUrlNoSub;
      subBtn.style.display = hasNoSub ? '' : 'none';
      subBtn.querySelector('span').textContent = '🚫 Remove Subtitles';
    }

    // Configure download button
    const dlBtn = $('#download-btn');
    if (dlBtn) {
      const baseName = (state.videoName || 'video.mp4').replace(/\.[^/.]+$/, '').replace(/[^a-z0-9_-]/gi, '_');
      dlBtn.href = resolveUrl(state.enhancedVideoUrl);
      dlBtn.download = `MAVISE_Enhanced_${baseName}.mp4`;
    }

    // Display metrics (with extra safety)
    if (state.enhancedMetrics) {
      const { input, output } = state.enhancedMetrics;
      
      // Update Quick Stats
      const qsPesq = $('#stat-pesq-quick');
      const qsStoi = $('#stat-stoi-quick');
      if (qsPesq) qsPesq.textContent = output.pesq || '--';
      if (qsStoi) qsStoi.textContent = output.stoi || '--';

      // Update Detailed Comparison Bars
      const pInput = $('#pesq-input-bar');
      const pOutput = $('#pesq-output-bar');
      const pGain = $('#pesq-gain');
      
      if (pInput && pOutput && pGain) {
         // PESQ max is 4.5
         pInput.style.width = `${(input.pesq / 4.5) * 100}%`;
         pOutput.style.width = `${(output.pesq / 4.5) * 100}%`;
         const pesqDiff = (output.pesq - input.pesq);
         pGain.textContent = (pesqDiff >= 0 ? '+' : '') + pesqDiff.toFixed(2);
         pGain.style.color = pesqDiff >= 0 ? 'var(--emerald)' : 'var(--red)';
      }

      const sInput = $('#stoi-input-bar');
      const sOutput = $('#stoi-output-bar');
      const sGain = $('#stoi-gain');

      if (sInput && sOutput && sGain) {
         // STOI max is 1.0
         sInput.style.width = `${input.stoi * 100}%`;
         sOutput.style.width = `${output.stoi * 100}%`;
         const stoiDiff = Math.round((output.stoi - input.stoi) * 100);
         sGain.textContent = (stoiDiff >= 0 ? '+' : '') + stoiDiff + '%';
         sGain.style.color = stoiDiff >= 0 ? 'var(--emerald)' : 'var(--red)';
      }

      // Respect user preference: do not auto-reveal stats or comparison cards
    }

    // Update Spectrogram Images
    const outSpecImg = $('#output-spec-img');
    if (outSpecImg) outSpecImg.src = resolveUrl(state.outputSpecUrl) || '';
    
    const inSpecImg = $('#input-spec-img');
    if (inSpecImg) inSpecImg.src = resolveUrl(state.inputSpecUrl) || '';
    
    const compOutSpecImg = $('#compare-output-spec-img');
    if (compOutSpecImg) compOutSpecImg.src = resolveUrl(state.outputSpecUrl) || '';

  } catch (err) {
    console.error('showResult crash:', err);
    showToast('Display error. Please refresh.');
  }
}

// ── TOGGLE HANDLERS ──
$('#stats-toggle-btn').addEventListener('click', () => {
  const card = $('#stats-card');
  const isVisible = card.style.display !== 'none';
  card.style.display = isVisible ? 'none' : 'block';
});

$('#compare-toggle-btn').addEventListener('click', () => {
  const card = $('#compare-card');
  const isVisible = card.style.display !== 'none';
  card.style.display = isVisible ? 'none' : 'block';
});

$('#spec-toggle-btn').addEventListener('click', () => {
  const card = $('#spec-card');
  const isVisible = card.style.display !== 'none';
  card.style.display = isVisible ? 'none' : 'block';
  if (!isVisible) $('#compare-spec-card').style.display = 'none';
});

$('#compare-spec-toggle-btn').addEventListener('click', () => {
  const card = $('#compare-spec-card');
  const isVisible = card.style.display !== 'none';
  card.style.display = isVisible ? 'none' : 'block';
  if (!isVisible) $('#spec-card').style.display = 'none';
});

// Toggle burned-in subtitles on/off by swapping the player source.
$('#subtitle-toggle-btn').addEventListener('click', () => {
  if (!state.enhancedVideoUrlNoSub) return; // no subtitle-free version available
  const player = $('#result-player');
  const dlBtn = $('#download-btn');
  const label = $('#subtitle-toggle-btn').querySelector('span');
  const t = player ? player.currentTime : 0;
  const wasPlaying = player ? !player.paused : false;

  state.subtitlesOn = !state.subtitlesOn;
  const url = state.subtitlesOn ? state.enhancedVideoUrl : state.enhancedVideoUrlNoSub;

  if (player) {
    player.src = resolveUrl(url);
    player.load();
    // Restore playback position after the new source loads.
    player.addEventListener('loadedmetadata', function once() {
      try { player.currentTime = t; } catch (e) {}
      if (wasPlaying) player.play().catch(() => {});
      player.removeEventListener('loadedmetadata', once);
    });
  }
  if (dlBtn) dlBtn.href = resolveUrl(url);
  if (label) label.textContent = state.subtitlesOn ? '🚫 Remove Subtitles' : '💬 Show Subtitles';
});

// ── STUDIO: SAVE ──
$('#save-btn').addEventListener('click', async () => {
  if (!state.enhancedVideoUrl) return;

  try {
    showToast('Saving video...');
    // Fetch blob only when needed for saving
    const videoRes = await fetch(resolveUrl(state.enhancedVideoUrl));
    const blob = await videoRes.blob();

    const formData = new FormData();
    formData.append('video', blob, `enhanced_${state.videoName || 'video.mp4'}`);
    formData.append('user_id', state.userId);
    formData.append('original_name', state.videoName || 'Unknown.mp4');

    // If subtitles were fetched or we have a URL, we might need them. 
    // For now, let's just send the video as the backend handles basic saving.
    if (state.subtitleUrl) {
      const subRes = await fetch(resolveUrl(state.subtitleUrl));
      const subText = await subRes.text();
      formData.append('subtitles', new Blob([subText], { type: 'text/vtt' }), 'subtitles.vtt');
    }

    const res = await fetch(`${API}/user/save-video`, {
      method: 'POST',
      body: formData,
    });
    if (res.ok) {
      showToast('Saved to your account!');
    } else {
      showToast('Failed to save');
    }
  } catch (e) {
    showToast('Error saving video');
    console.error(e);
  }
});

// ── SAVED VIDEOS ──
async function loadSavedVideos() {
  try {
    const res = await fetch(`${API}/user/videos?user_id=${state.userId}`);
    const data = await res.json();
    const grid = $('#saved-grid');
    const empty = $('#saved-empty');

    if (!data.videos || data.videos.length === 0) {
      grid.innerHTML = '';
      grid.style.display = 'none';
      empty.style.display = 'block';
      return;
    }

    empty.style.display = 'none';
    grid.style.display = 'grid';
    grid.innerHTML = data.videos.map(v => {
      return `
      <div class="card" style="position:relative;">
        <button class="delete-vid-btn" onclick="deleteVideo(${v.id})" style="position:absolute;top:10px;right:10px;z-index:10;background:rgba(220,38,38,0.1);color:var(--red);border:1px solid var(--red);border-radius:50%;width:26px;height:26px;cursor:pointer;display:flex;align-items:center;justify-content:center;font-size:0.9rem;transition:all 0.2s ease;">×</button>
        <div class="section-label">${v.created_at}</div>
        <h4 style="font-size:1.05rem;margin-bottom:0.8rem;padding-right:25px;">${v.original_name}</h4>
        <div class="video-container">
          <video controls preload="metadata" src="${resolveUrl('/saved_videos/' + v.filename)}"></video>
        </div>
        <a class="btn btn-secondary btn-full btn-sm" href="${resolveUrl('/saved_videos/' + v.filename)}" download="MAVISE_History_${v.original_name.replace(/\.[^/.]+$/, '')}.mp4" style="margin-top:0.5rem;">
          ↓ Download MP4
        </a>
      </div>`;
    }).join('');

  } catch (e) {
    console.error('Failed to load saved videos:', e);
  }
}

async function deleteVideo(id) {
  if (!confirm('Are you sure you want to delete this video?')) return;
  
  try {
    const res = await fetch(`${API}/user/videos/${id}`, { method: 'DELETE' });
    if (res.ok) {
      showToast('Video deleted');
      loadSavedVideos();
    } else {
      showToast('Failed to delete');
    }
  } catch (e) {
    console.error('Delete error:', e);
    showToast('Cannot reach server');
  }
}

// ── SERVER CONNECTION SETTINGS ──
const customApiInput = $('#custom-api-url');
const serverSettingsPanel = $('#server-settings-panel');
const toggleSettingsBtn = $('#toggle-server-settings-btn');
const saveApiBtn = $('#save-api-url-btn');
const resetApiBtn = $('#reset-api-url-btn');
const statusBadge = $('#server-status-badge');

if (customApiInput) {
  customApiInput.value = API || '';
}

if (statusBadge) {
  if (API) {
    statusBadge.innerHTML = `Connected to: <span style="color:var(--emerald); word-break:break-all;">${API}</span>`;
  } else if (window.location.hostname !== 'localhost' && window.location.hostname !== '127.0.0.1') {
    statusBadge.innerHTML = `<span style="color:var(--red);">No backend configured (using same origin).</span>`;
  } else {
    statusBadge.innerHTML = `<span style="color:var(--emerald);">Local Mode (same origin: 127.0.0.1:8000)</span>`;
  }
}

if (toggleSettingsBtn && serverSettingsPanel) {
  toggleSettingsBtn.addEventListener('click', () => {
    const isHidden = serverSettingsPanel.style.display === 'none';
    serverSettingsPanel.style.display = isHidden ? 'block' : 'none';
  });
}

if (saveApiBtn) {
  saveApiBtn.addEventListener('click', () => {
    const newUrl = (customApiInput.value || '').trim().replace(/\/$/, '');
    try {
      if (newUrl) {
        localStorage.setItem('MAVISE_API_URL', newUrl);
        showToast('Backend URL saved!');
      } else {
        localStorage.removeItem('MAVISE_API_URL');
        showToast('Reset to default origin');
      }
    } catch (_) {}
    setTimeout(() => window.location.reload(), 400);
  });
}

if (resetApiBtn) {
  resetApiBtn.addEventListener('click', () => {
    try {
      localStorage.removeItem('MAVISE_API_URL');
    } catch (_) {}
    showToast('Reset to default');
    setTimeout(() => window.location.reload(), 400);
  });
}

// ── INIT ──
navigateTo('auth');
