"use strict";

const TAB_META = {
  overview: {
    title: "Overview",
    subtitle: "Daily attendance summary and shortage alerts",
  },
  attendance: {
    title: "Mark Attendance",
    subtitle: "Select a date and mark each student Present or Absent",
  },
  students: {
    title: "Students",
    subtitle: "Add, edit, search, and remove student records",
  },
  shortage: {
    title: "Below 75% Report",
    subtitle: "Students currently below the required attendance percentage",
  },
  portal: {
    title: "Student Portal",
    subtitle: "Self-check attendance percentage and daily history by roll number",
  },
};

const state = {
  activeTab: "overview",
  allStudents: [],
  departments: [],
  attendanceDate: todayISO(),
  attendanceRows: [],
  pendingStatuses: new Map(), // student_id -> 'Present' | 'Absent'
  deletingStudentId: null,
};

function todayISO() {
  const now = new Date();
  const offsetMs = now.getTimezoneOffset() * 60000;
  return new Date(now.getTime() - offsetMs).toISOString().slice(0, 10);
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

async function api(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || `Request failed (${res.status})`);
  }
  return data;
}

function showToast(message, type = "info") {
  const container = document.getElementById("toast-container");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = message;
  container.appendChild(el);
  setTimeout(() => el.remove(), 3200);
}

function pctClass(percentage) {
  if (percentage === null || percentage === undefined) return "neutral";
  if (percentage < 75) return "danger";
  if (percentage < 80) return "warn";
  return "safe";
}

function formatPct(percentage) {
  if (percentage === null || percentage === undefined) return "—";
  return `${Number(percentage).toFixed(1)}%`;
}

// ---- Navigation ----

function switchTab(tab) {
  state.activeTab = tab;
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tab);
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === `tab-${tab}`);
  });
  const meta = TAB_META[tab];
  document.getElementById("page-title").textContent = meta.title;
  document.getElementById("page-subtitle").textContent = meta.subtitle;

  if (tab === "overview") loadOverview();
  if (tab === "attendance") loadAttendanceSheet();
  if (tab === "students") loadStudents();
  if (tab === "shortage") loadShortage();
}

// ---- Shared Data Refresh ----

function populateDepartmentFilters(depts) {
  state.departments = depts;
  ["stu-dept-filter", "att-dept-filter"].forEach((id) => {
    const select = document.getElementById(id);
    const prev = select.value;
    select.innerHTML = `<option value="">All Departments</option>`;
    depts.forEach((dept) => {
      const opt = document.createElement("option");
      opt.value = dept;
      opt.textContent = dept;
      select.appendChild(opt);
    });
    if (depts.includes(prev)) select.value = prev;
  });
}

function populateRollDatalist(students) {
  const datalist = document.getElementById("roll-datalist");
  datalist.innerHTML = students
    .map((s) => `<option value="${escapeHtml(s.roll_no)}">${escapeHtml(s.name)}</option>`)
    .join("");
}

async function refreshGlobalState() {
  const [summary, stuData] = await Promise.all([
    api(`/api/summary?date=${encodeURIComponent(todayISO())}`),
    api("/api/students"),
  ]);
  state.allStudents = stuData.students;
  populateDepartmentFilters(summary.departments || []);
  populateRollDatalist(state.allStudents);
  document.getElementById("nav-below-count").textContent = summary.below_75_count;
  return summary;
}

// ---- Overview Tab ----

async function loadOverview() {
  try {
    const [summary, belowData] = await Promise.all([
      refreshGlobalState(),
      api("/api/reports/below-75?threshold=75"),
    ]);

    document.getElementById("kpi-total").textContent = summary.total_students;
    document.getElementById("kpi-days").textContent = `${summary.total_recorded_days} day(s) recorded`;
    document.getElementById("kpi-avg").textContent =
      summary.average_percentage !== null ? `${summary.average_percentage.toFixed(1)}%` : "—";
    document.getElementById("kpi-present-today").textContent = summary.today_present;
    document.getElementById("kpi-today-meta").textContent =
      summary.today_marked > 0
        ? `${summary.today_marked} marked · ${summary.today_absent} absent`
        : "Not marked yet today";
    document.getElementById("kpi-below").textContent = summary.below_75_count;

    const tbody = document.getElementById("overview-shortage-body");
    const rows = belowData.students.slice(0, 6);
    if (!rows.length) {
      tbody.innerHTML = `<tr><td colspan="5" class="empty-cell">No students below 75% attendance. Great job!</td></tr>`;
      return;
    }
    tbody.innerHTML = rows
      .map(
        (s) => `
      <tr>
        <td><span class="roll-code">${escapeHtml(s.roll_no)}</span></td>
        <td>${escapeHtml(s.name)}</td>
        <td>${s.present_count}/${s.total_classes}</td>
        <td><span class="pill pill-danger">${formatPct(s.percentage)}</span></td>
        <td>+${s.classes_needed} cls</td>
      </tr>`
      )
      .join("");
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ---- Mark Attendance Tab ----

async function loadAttendanceSheet() {
  const dateInput = document.getElementById("att-date");
  if (!dateInput.value) dateInput.value = todayISO();
  state.attendanceDate = dateInput.value;

  try {
    await refreshGlobalState();
    const data = await api(`/api/attendance?date=${encodeURIComponent(state.attendanceDate)}`);
    state.attendanceRows = data.records;
    state.pendingStatuses = new Map();

    let alreadyMarked = 0;
    data.records.forEach((r) => {
      if (r.status) alreadyMarked += 1;
      // Default unmarked rows to 'Present' so marking a full class takes minimal clicks
      state.pendingStatuses.set(r.student_id, r.status || "Present");
    });

    const stateEl = document.getElementById("att-date-state");
    stateEl.innerHTML =
      alreadyMarked > 0
        ? `Showing saved attendance for <strong>${escapeHtml(state.attendanceDate)}</strong> (${alreadyMarked}/${data.records.length} previously marked)`
        : `New sheet for <strong>${escapeHtml(state.attendanceDate)}</strong> — defaulted to Present for quick marking`;

    renderAttendanceRows();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function getFilteredAttendanceRows() {
  const dept = document.getElementById("att-dept-filter").value.toLowerCase();
  const q = document.getElementById("att-search").value.trim().toLowerCase();
  return state.attendanceRows.filter((r) => {
    if (dept && r.department.toLowerCase() !== dept) return false;
    if (q && !r.roll_no.toLowerCase().includes(q) && !r.name.toLowerCase().includes(q)) {
      return false;
    }
    return true;
  });
}

function updateLiveCounts() {
  let present = 0;
  let absent = 0;
  state.attendanceRows.forEach((r) => {
    const st = state.pendingStatuses.get(r.student_id) || "Present";
    if (st === "Present") present += 1;
    else absent += 1;
  });
  document.getElementById("att-live-counts").textContent =
    `Present: ${present} · Absent: ${absent}`;
}

function renderAttendanceRows() {
  const tbody = document.getElementById("attendance-body");
  const rows = getFilteredAttendanceRows();
  if (!rows.length) {
    tbody.innerHTML = `<tr><td colspan="4" class="empty-cell">No students match the current filter.</td></tr>`;
    updateLiveCounts();
    return;
  }
  tbody.innerHTML = rows
    .map((r) => {
      const current = state.pendingStatuses.get(r.student_id) || "Present";
      return `
      <tr>
        <td><span class="roll-code">${escapeHtml(r.roll_no)}</span></td>
        <td><strong>${escapeHtml(r.name)}</strong></td>
        <td>${escapeHtml(r.department)} · Year ${r.year}</td>
        <td class="text-right">
          <div class="toggle-group" role="group" aria-label="Status for ${escapeHtml(r.name)}">
            <button type="button" class="toggle-btn present ${current === "Present" ? "active" : ""}"
              data-student-id="${r.student_id}" data-status="Present">Present</button>
            <button type="button" class="toggle-btn absent ${current === "Absent" ? "active" : ""}"
              data-student-id="${r.student_id}" data-status="Absent">Absent</button>
          </div>
        </td>
      </tr>`;
    })
    .join("");
  updateLiveCounts();
}

async function saveAttendance() {
  if (!state.attendanceRows.length) {
    showToast("Add students before marking attendance.", "error");
    return;
  }
  const records = state.attendanceRows.map((r) => ({
    student_id: r.student_id,
    status: state.pendingStatuses.get(r.student_id) || "Present",
  }));

  try {
    const result = await api("/api/attendance", {
      method: "POST",
      body: JSON.stringify({ date: state.attendanceDate, records }),
    });
    showToast(
      `Saved ${result.saved_count} records for ${result.date} (${result.present_count} Present, ${result.absent_count} Absent).`,
      "success"
    );
    await loadAttendanceSheet();
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ---- Students Tab ----

async function loadStudents() {
  const search = document.getElementById("stu-search").value.trim();
  const dept = document.getElementById("stu-dept-filter").value;
  const year = document.getElementById("stu-year-filter").value;

  const params = new URLSearchParams();
  if (search) params.set("search", search);
  if (dept) params.set("department", dept);
  if (year) params.set("year", year);

  try {
    await refreshGlobalState();
    const data = await api(`/api/students?${params.toString()}`);
    const tbody = document.getElementById("students-body");
    if (!data.students.length) {
      tbody.innerHTML = `<tr><td colspan="7" class="empty-cell">No students found. Click "+ Add Student" to get started.</td></tr>`;
      return;
    }

    tbody.innerHTML = data.students
      .map((s) => {
        const cls = pctClass(s.percentage);
        const width = s.percentage === null ? 0 : Math.min(100, s.percentage);
        return `
        <tr>
          <td><span class="roll-code">${escapeHtml(s.roll_no)}</span></td>
          <td><strong>${escapeHtml(s.name)}</strong></td>
          <td>${escapeHtml(s.department)}</td>
          <td>Year ${s.year}</td>
          <td>${s.present_count} / ${s.total_classes}</td>
          <td>
            <div class="progress-cell">
              <div class="progress-track">
                <div class="progress-fill fill-${cls}" style="width: ${width}%"></div>
              </div>
              <span class="pill pill-${cls}">${formatPct(s.percentage)}</span>
            </div>
          </td>
          <td class="text-right">
            <button class="btn btn-ghost btn-sm" data-view-roll="${escapeHtml(s.roll_no)}">View</button>
            <button class="btn btn-secondary btn-sm" data-edit-id="${s.id}">Edit</button>
            <button class="btn btn-secondary btn-sm" data-delete-id="${s.id}" data-delete-name="${escapeHtml(s.name)}">Delete</button>
          </td>
        </tr>`;
      })
      .join("");
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ---- Below 75% Tab ----

async function loadShortage() {
  const threshold = Number(document.getElementById("threshold-select").value || 75);
  try {
    await refreshGlobalState();
    const data = await api(`/api/reports/below-75?threshold=${threshold}`);
    const tbody = document.getElementById("shortage-body");
    if (!data.students.length) {
      tbody.innerHTML = `<tr><td colspan="7" class="empty-cell">No students are below ${threshold}% attendance.</td></tr>`;
      return;
    }
    tbody.innerHTML = data.students
      .map(
        (s) => `
      <tr>
        <td><span class="roll-code">${escapeHtml(s.roll_no)}</span></td>
        <td><strong>${escapeHtml(s.name)}</strong></td>
        <td>${escapeHtml(s.department)} · Year ${s.year}</td>
        <td>${s.present_count} / ${s.total_classes}</td>
        <td>
          <div class="progress-cell">
            <div class="progress-track">
              <div class="progress-fill fill-danger" style="width: ${Math.min(100, s.percentage)}%"></div>
            </div>
            <span class="pill pill-danger">${formatPct(s.percentage)}</span>
          </div>
        </td>
        <td>${s.classes_needed > 0 ? `<strong>${s.classes_needed}</strong> consecutive classes` : "—"}</td>
        <td class="text-right">
          <button class="btn btn-ghost btn-sm" data-view-roll="${escapeHtml(s.roll_no)}">View Log</button>
        </td>
      </tr>`
      )
      .join("");
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ---- Student Portal Tab ----

async function lookupPortal(rollNo) {
  const container = document.getElementById("portal-result");
  const clean = rollNo.trim();
  if (!clean) return;

  try {
    const data = await api(`/api/portal/${encodeURIComponent(clean)}`);
    const s = data.student;
    const cls = s.percentage === null ? "neutral" : s.is_below_75 ? "danger" : "safe";
    const statusLabel =
      s.percentage === null
        ? "No classes yet"
        : s.is_below_75
          ? "Shortage (< 75%)"
          : "Eligible (≥ 75%)";

    let adviceHtml = `<div class="advice-box advice-neutral">No attendance classes have been recorded for this student yet.</div>`;
    if (s.percentage !== null && s.is_below_75) {
      adviceHtml = `<div class="advice-box advice-danger">Shortage Alert: Attend the next <strong>${s.classes_needed}</strong> consecutive class(es) to reach 75%.</div>`;
    } else if (s.percentage !== null) {
      adviceHtml = `<div class="advice-box advice-safe">You are safe! You can miss up to <strong>${s.safe_absences}</strong> upcoming class(es) and remain at or above 75%.</div>`;
    }

    const historyRows = data.history.length
      ? data.history
          .map(
            (h) => `
          <tr>
            <td><span class="roll-code">${escapeHtml(h.attendance_date)}</span></td>
            <td>
              <span class="pill ${h.status === "Present" ? "pill-safe" : "pill-danger"}">
                ${escapeHtml(h.status)}
              </span>
            </td>
          </tr>`
          )
          .join("")
      : `<tr><td colspan="2" class="empty-cell">No attendance records yet.</td></tr>`;

    container.classList.remove("hidden");
    container.innerHTML = `
      <div class="card">
        <div class="portal-hero">
          <div>
            <span class="roll-code">${escapeHtml(s.roll_no)}</span>
            <h3 style="margin: 4px 0 2px; font-size: 22px;">${escapeHtml(s.name)}</h3>
            <p class="card-sub">${escapeHtml(s.department)} · Year ${s.year}</p>
            <div class="portal-stats">
              <div class="portal-stat"><span>Present</span><strong>${s.present_count}</strong></div>
              <div class="portal-stat"><span>Absent</span><strong>${s.absent_count}</strong></div>
              <div class="portal-stat"><span>Total Classes</span><strong>${s.total_classes}</strong></div>
            </div>
          </div>
          <div class="portal-pct ${cls}">
            <strong>${formatPct(s.percentage)}</strong>
            <span>${statusLabel}</span>
          </div>
        </div>
        ${adviceHtml}
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Date</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>${historyRows}</tbody>
          </table>
        </div>
      </div>`;
  } catch (err) {
    container.classList.remove("hidden");
    container.innerHTML = `<div class="card" style="padding: 20px; color: var(--danger);">${escapeHtml(err.message)}</div>`;
  }
}

// ---- Add / Edit / Delete Modals ----

function openStudentModal(student = null) {
  const modal = document.getElementById("student-modal");
  const errBox = document.getElementById("stu-form-error");
  errBox.classList.add("hidden");

  if (student) {
    document.getElementById("modal-title").textContent = "Edit Student";
    document.getElementById("stu-id").value = student.id;
    document.getElementById("stu-roll").value = student.roll_no;
    document.getElementById("stu-name").value = student.name;
    document.getElementById("stu-dept").value = student.department;
    document.getElementById("stu-year").value = String(student.year);
  } else {
    document.getElementById("modal-title").textContent = "Add Student";
    document.getElementById("student-form").reset();
    document.getElementById("stu-id").value = "";
    document.getElementById("stu-year").value = "1";
  }

  modal.classList.remove("hidden");
  document.getElementById("stu-roll").focus();
}

function closeStudentModal() {
  document.getElementById("student-modal").classList.add("hidden");
}

async function handleStudentSubmit(event) {
  event.preventDefault();
  const id = document.getElementById("stu-id").value.trim();
  const payload = {
    roll_no: document.getElementById("stu-roll").value.trim(),
    name: document.getElementById("stu-name").value.trim(),
    department: document.getElementById("stu-dept").value.trim(),
    year: Number(document.getElementById("stu-year").value),
  };
  const errBox = document.getElementById("stu-form-error");
  errBox.classList.add("hidden");

  try {
    if (id) {
      await api(`/api/students/${id}`, {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      showToast("Student updated successfully.", "success");
    } else {
      await api("/api/students", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      showToast("Student added successfully.", "success");
    }
    closeStudentModal();
    await refreshActiveTab();
  } catch (err) {
    errBox.textContent = err.message;
    errBox.classList.remove("hidden");
  }
}

function openDeleteModal(studentId, name) {
  state.deletingStudentId = studentId;
  document.getElementById("delete-copy").textContent =
    `Delete "${name}"? This will also remove all of their recorded attendance.`;
  document.getElementById("delete-modal").classList.remove("hidden");
}

function closeDeleteModal() {
  state.deletingStudentId = null;
  document.getElementById("delete-modal").classList.add("hidden");
}

async function confirmDelete() {
  if (!state.deletingStudentId) return;
  try {
    await api(`/api/students/${state.deletingStudentId}`, { method: "DELETE" });
    showToast("Student deleted.", "success");
    closeDeleteModal();
    await refreshActiveTab();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function refreshActiveTab() {
  if (state.activeTab === "overview") await loadOverview();
  else if (state.activeTab === "attendance") await loadAttendanceSheet();
  else if (state.activeTab === "students") await loadStudents();
  else if (state.activeTab === "shortage") await loadShortage();
  else await refreshGlobalState();
}

// ---- Wire Events ----

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("att-date").value = todayISO();

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  document.addEventListener("click", (e) => {
    const gotoBtn = e.target.closest("[data-goto]");
    if (gotoBtn) {
      switchTab(gotoBtn.dataset.goto);
      return;
    }

    const toggle = e.target.closest(".toggle-btn");
    if (toggle) {
      const sid = Number(toggle.dataset.studentId);
      const status = toggle.dataset.status;
      state.pendingStatuses.set(sid, status);
      const group = toggle.closest(".toggle-group");
      group.querySelectorAll(".toggle-btn").forEach((b) => {
        b.classList.toggle("active", b.dataset.status === status);
      });
      updateLiveCounts();
      return;
    }

    const editBtn = e.target.closest("[data-edit-id]");
    if (editBtn) {
      const sid = Number(editBtn.dataset.editId);
      const student = state.allStudents.find((s) => s.id === sid);
      if (student) openStudentModal(student);
      return;
    }

    const deleteBtn = e.target.closest("[data-delete-id]");
    if (deleteBtn) {
      openDeleteModal(Number(deleteBtn.dataset.deleteId), deleteBtn.dataset.deleteName);
      return;
    }

    const viewRoll = e.target.closest("[data-view-roll]");
    if (viewRoll) {
      const roll = viewRoll.dataset.viewRoll;
      document.getElementById("portal-roll-input").value = roll;
      switchTab("portal");
      lookupPortal(roll);
    }
  });

  document.getElementById("btn-quick-add").addEventListener("click", () => openStudentModal());
  document.getElementById("btn-add-student").addEventListener("click", () => openStudentModal());
  document.getElementById("btn-close-modal").addEventListener("click", closeStudentModal);
  document.getElementById("btn-cancel-modal").addEventListener("click", closeStudentModal);
  document.getElementById("student-form").addEventListener("submit", handleStudentSubmit);

  document.getElementById("btn-close-delete").addEventListener("click", closeDeleteModal);
  document.getElementById("btn-cancel-delete").addEventListener("click", closeDeleteModal);
  document.getElementById("btn-confirm-delete").addEventListener("click", confirmDelete);

  document.getElementById("att-date").addEventListener("change", loadAttendanceSheet);
  document.getElementById("att-dept-filter").addEventListener("change", renderAttendanceRows);
  document.getElementById("att-search").addEventListener("input", renderAttendanceRows);
  document.getElementById("btn-save-attendance").addEventListener("click", saveAttendance);

  document.getElementById("btn-mark-all-present").addEventListener("click", () => {
    getFilteredAttendanceRows().forEach((r) => state.pendingStatuses.set(r.student_id, "Present"));
    renderAttendanceRows();
  });
  document.getElementById("btn-mark-all-absent").addEventListener("click", () => {
    getFilteredAttendanceRows().forEach((r) => state.pendingStatuses.set(r.student_id, "Absent"));
    renderAttendanceRows();
  });

  document.getElementById("stu-search").addEventListener("input", loadStudents);
  document.getElementById("stu-dept-filter").addEventListener("change", loadStudents);
  document.getElementById("stu-year-filter").addEventListener("change", loadStudents);

  document.getElementById("threshold-select").addEventListener("change", loadShortage);

  document.getElementById("portal-form").addEventListener("submit", (e) => {
    e.preventDefault();
    lookupPortal(document.getElementById("portal-roll-input").value);
  });

  // Initial load
  loadOverview();
});
