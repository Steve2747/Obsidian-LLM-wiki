(() => {
  "use strict";

  const params = new URLSearchParams(window.location.search);
  const requestedCaseId = /^case_[a-f0-9]{20}$/.test(params.get("case") || "")
    ? params.get("case")
    : null;
  const requestedSurface = ["browser", "obsidian"].includes(params.get("surface"))
    ? params.get("surface")
    : null;
  if (requestedSurface) localStorage.setItem("llmWikiRailSurface", requestedSurface);
  const clientSurface = requestedSurface
    || localStorage.getItem("llmWikiRailSurface")
    || "browser";
  const token = params.get("token") || sessionStorage.getItem("llmWikiRailToken");
  if (token) {
    sessionStorage.setItem("llmWikiRailToken", token);
    history.replaceState({}, "", requestedCaseId ? `/?case=${requestedCaseId}` : "/");
  }

  const state = {
    snapshot: null,
    selected: null,
    detail: null,
    filter: "needs",
    contentFilter: "all",
    operationFilter: "all",
    laneFilter: "all",
    settings: null,
    settingsOpening: 0,
    settingsRequest: 0,
    consolidationPlan: null,
    consolidationBusy: false,
    consolidationDismissed: null,
    consolidationReturnFocus: null,
    locationRestart: null,
    railInstance: null,
    isolationPlan: null,
    organizationPlan: null,
    componentPlans: {},
    update: null,
    updateLoading: false,
    updateAuthorizationFallback: false,
    expansions: null,
    expansionsLoading: false,
    expansionSelected: null,
    expansionPlan: null,
    expansionAction: null,
    adoptions: null,
    adoptionsLoading: false,
    knowledgeSystem: "wiki",
    explore: { garden: null, molecular: null },
    exploreLoading: { garden: false, molecular: false },
    exploreFocus: { garden: "connect", molecular: "develop" },
    exploreVisible: { garden: 5, molecular: 5 },
    molecularNode: null,
    molecularOrigin: "all",
    molecularType: "all",
    molecularGraphLoading: false,
    companionDetail: null,
    companionView: "side",
    companionChangeIndex: 0,
    companionDecision: null,
    reviewRepairPlan: null,
    reviewRepairBusy: false,
    railView: "studio",
    viewInitialized: false,
    connected: false,
    requestedCaseId,
    renderedCompanionCaseId: null,
    renderedCompanionRevision: null,
    renderedCaseId: null,
    renderedCaseRevision: null,
    clientSurface,
    knowledgePeekReturnFocus: null,
    knowledgePeekContext: "wiki"
  };
  const KNOWLEDGE_PEEK_CONTEXTS = {
    wiki: {
      approvedKind: "APPROVED WIKI PAGE",
      approvedStatus: "Read the approved page without leaving your current review.",
      pendingKind: "PROPOSED · NOT APPROVED",
      pendingStatus: "This is another exact proposal in the same canonical inbox."
    },
    source: {
      approvedKind: "SOURCE EVIDENCE",
      approvedStatus: "Inspect the exact passages used here, then expand into the full captured source."
    },
    report: {
      approvedKind: "RESEARCH REPORT · CONTEXT ONLY",
      approvedStatus: "The report organizes the research; verified original sources remain the factual evidence."
    }
  };
  const OPTIONAL_EMPTY_SETTINGS = new Set([
    "garden_creation_root",
    "garden_home",
    "molecular_creation_root"
  ]);
  const $ = (id) => document.getElementById(id);

  function componentFields(component) {
    const choice = $(`${component}-setup-choice`).value;
    $(`${component}-setup-fields`).hidden = choice === "skip" || choice === "unset";
    $(`${component}-setup-preview`).disabled = choice === "unset";
    $(`${component}-setup-apply`).hidden = choice === "unset" || choice === "skip";
    $(`${component}-setup-preview`).textContent = choice === "skip" ? "Remember Skip" : "Preview setup";
    if (component === "garden") $("garden-setup-quiesced-label").hidden = choice !== "create";
  }

  function renderComponentSetup() {
    for (const component of ["garden", "molecular"]) {
      const saved = state.settings?.component_setup?.[component] || {};
      const values = state.settings?.values || {};
      const fallback = component === "garden" ? "Human/Garden" : "Human/MZ";
      if(component==="garden"){
        const available=saved.create_available===true;
        $("garden-setup-create").disabled=!available;$("garden-setup-create").hidden=!available;
        $("garden-setup-description").textContent=available?"Create a human-owned Garden from the verified starter, connect your existing Home, or skip setup.":"Connect your existing Garden Home without changing notes, or skip setup. This Library package does not include a Garden starter.";
      }
      $(`${component}-setup-choice`).value = component==="garden"&&saved.choice==="create"&&saved.create_available!==true?"unset":saved.choice||"unset";
      $(`${component}-setup-location`).value = saved.location || (component === "garden" ? values.garden_creation_root || values.garden_roots?.[0] : values.molecular_zettelkasten_root !== "inherit" && values.molecular_zettelkasten_root) || fallback;
      if (component === "garden") $("garden-setup-home").value = values.garden_home || $("garden-setup-location").value + "/Home.md";
      $(`${component}-setup-summary`).textContent = saved.choice === "unset" ? "— optional" : `— ${humanize(saved.choice)} saved`;
      if (saved.choice !== "unset") $(`${component}-setup-status`).textContent = `${humanize(saved.choice)} remembered${saved.location ? ` at ${saved.location}` : ""}. Advice ${saved.enabled ? "enabled" : "off"}${saved.installed_version ? `; starter ${saved.installed_version}` : ""}. Notes and protections remain.`;
      componentFields(component);
      if (component === "garden") {
        const link = $("garden-setup-open-home"); link.hidden = !values.garden_home;
        if (values.garden_home) link.href = obsidianHref(values.garden_home);
      }
    }
  }

  async function componentAction(component, action) {
    const status = $(`${component}-setup-status`), apply = $(`${component}-setup-apply`);
    apply.disabled = true;
    try {
      const choice = $(`${component}-setup-choice`).value;
      const request = action === "preview" ? { action: "setup-preview", component, choice, destination: $(`${component}-setup-location`).value.trim(), home: component === "garden" ? $("garden-setup-home").value.trim() : null, quiesced: component === "garden" && $("garden-setup-quiesced").checked } : { action: "apply", plan_id: state.componentPlans[component]?.plan_id };
      const result = await api("/api/organization", { method: "POST", body: JSON.stringify(request) });
      $(`${component}-setup-plan`).textContent = JSON.stringify(result, null, 2);
      if (action === "preview") {
        state.componentPlans[component] = result;
        if (choice === "skip" && result.safe_to_apply) return await componentAction(component, "apply");
        apply.disabled = !result.safe_to_apply;
        status.textContent = result.safe_to_apply ? choice === "create" ? `Install ${result.starter_asset_count} verified starter files at ${result.destination}; templates at ${result.template_folder}. Add human no-write protection and exclude Guide examples from agent reads. Existing Obsidian settings and advice state stay unchanged.` : `Connect ${result.destination}. Add human no-write protection and remember your choice. No note or template is opened, moved or rewritten. Existing advice and processing settings still govern this location.` : result.blocked.map(item => `${item.path}: ${item.reason}`).join("; ");
      } else {
        state.componentPlans[component] = null;
        await loadSettings();
        await refresh();
        status.textContent = choice === "skip" ? "Skip remembered. No folders created; existing assets, locations, protections and advice state remain." : "Setup saved. Open your ordinary Home note in Obsidian; advice remains separately controlled in General.";
      }
    } catch (error) { state.componentPlans[component] = null; status.textContent = error.message; }
  }

  function setConsolidationStep(step, title, intro) {
    $("consolidation-step").textContent = step === "prompt" ? "LIBRARY SETUP" : step === "review" ? "REVIEW LIBRARY LOCATION" : "LOCATION UPDATED";
    $("consolidation-title").textContent = title;
    $("consolidation-intro").textContent = intro;
    for (const name of ["prompt", "review", "success"]) $("consolidation-" + name).hidden = name !== step;
    $("consolidation-status").textContent = "";
    const dialog = $("consolidation-dialog");
    if (!dialog.open) dialog.showModal();
    $("consolidation-title").focus();
  }

  function renderConsolidationOffer() {
    const offer = state.snapshot?.consolidation;
    $("consolidation-return").hidden = !offer;
    if (!offer || offer.choice || state.consolidationDismissed === offer.upgrade_id || state.locationRestart
      || $("consolidation-dialog").open || !$("migration-prompt").hidden
      || !$("settings-drawer").hidden || !$("update-dialog").hidden) return;
    $("consolidation-prompt-current").textContent = offer.current_folder;
    state.consolidationReturnFocus = $("settings-toggle");
    setConsolidationStep("prompt", "Give your Library its own folder",
      "Give the LLM Wiki knowledge system a folder inside your existing Obsidian vault. Use LLM Wiki or choose your own name. Keep opening the same outer vault in Obsidian.");
  }

  function refreshConsolidationControls() {
    const busy = state.consolidationBusy || Boolean(state.locationRestart);
    const confirmed = state.consolidationPlan?.safe_to_apply === true;
    for (const id of ["destination", "quiesced", "close"]) $("consolidation-" + id).disabled = busy;
    $("consolidation-preview").hidden = confirmed;
    $("consolidation-preview").disabled = busy || !$("consolidation-quiesced").checked || !$("consolidation-destination").value.trim();
    $("consolidation-apply").hidden = !confirmed;
    $("consolidation-apply").disabled = busy || !confirmed;
    document.querySelectorAll("[data-consolidation-choice]").forEach(button => { button.disabled = busy; });
  }

  function resetConsolidationPreview() {
    state.consolidationPlan = null;
    $("consolidation-confirmation").hidden = true;
    $("consolidation-technical").hidden = true;
    $("consolidation-technical").open = false;
    const name = $("consolidation-destination").value.trim();
    $("consolidation-folder-name").textContent = name || "the new LLM Wiki folder";
    $("consolidation-groups").hidden = true;
    $("consolidation-plan-notes").textContent = "Preview the exact files, any in-place settings changes, and any conflicts. Access policies are configured separately.";
    const vault = state.snapshot?.consolidation?.vault || state.expansions?.connection?.outer_library;
    const separator = vault?.includes("\\") ? "\\" : "/";
    const destination = vault ? vault.replace(/[\\/]*$/, separator) + name : name;
    $("consolidation-destination-path").textContent = name ? destination : "Choose a folder name";
    $("consolidation-status").textContent = "";
    refreshConsolidationControls();
  }

  function openConsolidationReview(trigger = null) {
    if (state.locationRestart) return;
    if (trigger) state.consolidationReturnFocus = trigger;
    $("consolidation-current").textContent = state.snapshot?.consolidation?.current_folder
      || state.expansions?.connection?.llm_wiki_root || state.snapshot?.product?.vault_name || "Current vault root";
    $("consolidation-destination").value = "LLM Wiki";
    $("consolidation-quiesced").checked = false;
    resetConsolidationPreview();
    setConsolidationStep("review", "Review your Library move",
      "Choose a folder inside this vault. Preview the exact move before applying it.");
  }

  async function chooseConsolidation(choice) {
    const offer = state.snapshot?.consolidation;
    if (!offer || state.consolidationBusy || state.locationRestart) return;
    state.consolidationBusy = true;
    refreshConsolidationControls();
    try {
      const saved = await api("/api/migration/consolidation-choice", {
        method: "POST", body: JSON.stringify({upgrade_id: offer.upgrade_id, choice})
      });
      state.consolidationDismissed = offer.upgrade_id;
      state.snapshot.consolidation = saved;
      if (choice === "review") openConsolidationReview();
      else $("consolidation-dialog").close();
    } catch (error) {
      $("consolidation-status").textContent = error.message;
    } finally {
      state.consolidationBusy = false;
      refreshConsolidationControls();
    }
  }

  async function reviewConsolidation(action) {
    if (state.consolidationBusy || state.locationRestart) return;
    if (action === "apply" && !state.consolidationPlan?.safe_to_apply) return;
    state.consolidationBusy = true;
    refreshConsolidationControls();
    $("consolidation-status").textContent = action === "preview" ? "Checking the folders and files…" : "Moving and verifying the reviewed files…";
    try {
      const request = action === "preview" ? {
        action, operation: "library_consolidation",
        destination: $("consolidation-destination").value.trim(),
        quiesced: $("consolidation-quiesced").checked,
      } : {action, plan_id: state.consolidationPlan.plan_id};
      const result = await api("/api/organization", {method: "POST", body: JSON.stringify(request)});
      if (action === "apply") return;
      state.consolidationPlan = result;
      $("consolidation-current").textContent = result.location_effects?.before?.root || $("consolidation-current").textContent;
      $("consolidation-destination-path").textContent = result.location_effects?.after?.root || result.destination;
      $("consolidation-plan").textContent = JSON.stringify(result, null, 2);
      $("consolidation-technical").hidden = false;
      $("consolidation-confirmation").hidden = !result.safe_to_apply;
      const counts = {Raw: 0, Review: 0, Wiki: 0, supporting: 0};
      const launchers = new Set((result.vault_launchers || []).map(record => record.path));
      let kept = 0;
      for (const record of result.records) {
        if (launchers.has(record.source)) continue;
        if (!record.delete_source) { kept += 1; continue; }
        const folder = record.source.split("/")[0];
        counts[["Raw", "Review", "Wiki"].includes(folder) ? folder : "supporting"] += 1;
      }
      const groups = $("consolidation-groups");
      groups.replaceChildren();
      for (const [folder, count] of Object.entries(counts)) {
        const item = document.createElement("li");
        const noun = count === 1 ? "file" : "files";
        item.textContent = folder === "supporting" ? `${count} supporting ${noun}` : `${count} ${noun} in ${folder}`;
        groups.append(item);
      }
      groups.hidden = false;
      const notes = [];
      if (kept) notes.push(`${kept} selected files also leave a copy or entry at their original path.`);
      if (launchers.size) notes.push(`${launchers.size} compatibility launchers remain at their original paths.`);
      if (result.records.some(record => record.destination_mode !== undefined)) notes.push("The plan makes an unchanged kit launcher runnable at its new location.");
      if (result.host_configuration_change) notes.push("The Obsidian templates setting is updated in place to point to the new folder.");
      notes.push("Open the exact file details to review the full plan.");
      $("consolidation-plan-notes").textContent = notes.join(" ");
      $("consolidation-confirmation").textContent = "Apply the reviewed move. Decision Studio will reconnect from the new folder when it is ready.";
      $("consolidation-status").textContent = result.safe_to_apply ? "" : result.blocked.slice(0, 4).map(item => `${item.path}: ${item.reason}`).join("\n");
    } catch (error) {
      if (!state.locationRestart) {
        resetConsolidationPreview();
        $("consolidation-status").textContent = action === "apply" && error.message.startsWith("Plan changed")
          ? "The reviewed files or folders changed. Preview the move again before applying."
          : error.message;
      }
    } finally {
      state.consolidationBusy = false;
      refreshConsolidationControls();
      if (action === "preview" && state.consolidationPlan?.safe_to_apply) $("consolidation-apply").focus();
    }
  }

  function showConsolidationCompletion(destination, status) {
    $("consolidation-new-root").textContent = destination;
    $("consolidation-reconnect").textContent = status === "starting"
      ? "Decision Studio is reconnecting in this tab."
      : status === "connected" ? "Decision Studio reconnected in this tab."
      : "Studio could not reconnect automatically. Stop this Studio server, then open Launch Decision Studio from the folder above and use its new local link.";
    $("consolidation-done").hidden = status === "starting";
    setConsolidationStep("success", "Library consolidation complete",
      "The reviewed files are in their new LLM Wiki folder.");
  }

  async function reconnectAfterMove(notice) {
    for (let attempt = 0; attempt < 12; attempt += 1) {
      await new Promise(resolve => setTimeout(resolve, 700));
      try {
        const response = await fetch("/api/health", {
          headers: {Authorization: `Bearer ${token || ""}`}, signal: AbortSignal.timeout(1500),
        });
        const health = await response.json();
        if (health.restart_status === "failed") break;
        if (response.ok && health.handoff_receipt === notice.receipt_id && health.library_root === notice.destination) {
          if (notice.operation === "library_consolidation") sessionStorage.setItem("llmWikiRailCompletedMove", notice.receipt_id);
          window.location.reload();
          return;
        }
      } catch {
        // The listener may still be finishing startup. Try the same origin again.
      }
    }
    showRestartFallback(notice);
  }

  function showRestartFallback(notice) {
    $("connection-heading").textContent = "Reopen Decision Studio";
    $("live-label").textContent = "Reopen required";
    $("connection-detail").textContent = notice.destination
      ? `Stop this Studio server and open Launch Decision Studio from ${notice.destination}.` : notice.error;
    if (notice.operation === "library_consolidation" && notice.phase === "finalized") {
      showConsolidationCompletion(notice.destination, "manual");
    } else if ($("consolidation-dialog").open) {
      $("consolidation-status").textContent = notice.error;
    }
  }

  function pauseForLocationRestart(notice) {
    if (state.locationRestart) return;
    state.locationRestart = notice;
    state.organizationPlan = null;
    state.consolidationPlan = null;
    $("organization-apply").disabled = true;
    $("organization-preview").disabled = true;
    $("connection-panel").dataset.restart = "";
    $("connection-panel").hidden = false;
    $("connection-retry").hidden = true;
    if (notice.restart_status === "starting" && notice.receipt_id) {
      $("connection-heading").textContent = "Reconnecting Decision Studio";
      $("live-label").textContent = "Reconnecting";
      $("connection-detail").textContent = `Opening ${notice.destination} in this tab.`;
      if (notice.operation === "library_consolidation" && notice.phase === "finalized") {
        showConsolidationCompletion(notice.destination, "starting");
      }
      reconnectAfterMove(notice);
    } else {
      showRestartFallback(notice);
    }
    refreshConsolidationControls();
  }

  async function organizationAction(action) {
    if (state.locationRestart) return;
    if (action === "preview" && $("organization-operation").value === "library_consolidation") {
      openConsolidationReview($("organization-preview"));
      return;
    }
    const preview = $("organization-preview"), apply = $("organization-apply"), output = $("organization-plan"), status = $("organization-status");
    preview.disabled = true; apply.disabled = true;
    try {
      const payload = action === "preview" ? {
        action, operation: $("organization-operation").value, destination: $("organization-destination").value.trim(),
        source_vault: $("organization-source-vault").value.trim(), source_roots: $("organization-source-roots").value.split(/\r?\n/).map(v => v.trim()).filter(Boolean), remap_references: $("organization-remap").checked, quiesced: $("organization-quiesced").checked
      } : ["check", "repair-preview"].includes(action) ? { action, source_roots: $("organization-reference-paths").value.split(/\r?\n/).map(v => v.trim()).filter(Boolean), quiesced: $("organization-quiesced").checked } : { action, plan_id: action === "apply" ? state.organizationPlan?.plan_id : $("organization-plan-id").value.trim(), quiesced: $("organization-quiesced").checked };
      const result = await api("/api/organization", { method: "POST", body: JSON.stringify(payload) });
      state.organizationPlan = ["preview", "repair-preview", "cleanup-preview"].includes(action) ? result : null;
      output.textContent = JSON.stringify(result, null, 2);
      $("organization-plan-id").value = result.plan_id || result.plan?.plan_id || payload.plan_id || "";
      apply.disabled = !["preview", "repair-preview", "cleanup-preview"].includes(action) || !result.safe_to_apply;
      status.textContent = ["preview", "repair-preview", "cleanup-preview"].includes(action) ? (result.safe_to_apply ? "Review the exact files, hashes, reference changes and exclusions before Apply." : "This plan is blocked. Repair the listed conflicts and preview again.") : action === "check" ? `Connection: ${String(result.readiness?.status || "unknown").replaceAll("_", " ")}. ${result.supported.length} supported reference changes; ${result.blocked.length} protected or blocked; ${result.unsupported.length} unsupported. Read the path checks and required actions below. Nothing was written.` : result.cleanup_completed ? "Cleanup recorded: only reviewed empty source directories were removed. Undo this cleanup before undoing its migration." : result.restart_required ? "Structural operation recorded. Close and reopen Studio and Obsidian at the displayed destination, then review the Librarian profile connection in Components before continuing." : result.connect_ready ? `Verified destination: ${result.connect_ready}. Connect it from Components when ready. Source-retirement rules are shown in the receipt.` : `Plan ${result.phase}.`;
      if (result.current_library_root) status.textContent = `Plan ${result.phase}. Studio is already connected to ${result.current_library_root}.`;
      if (result.restart_status === "starting") status.textContent = "Location change recorded. Decision Studio is reconnecting in this tab.";
    } catch (error) { state.organizationPlan = null; status.textContent = error.message; }
    finally { preview.disabled = Boolean(state.locationRestart); }
  }

  async function runtimeAction(action) {
    const preview = $("isolation-preview"), run = $("isolation-run"), output = $("isolation-plan");
    preview.disabled = true; run.disabled = true;
    try {
      const result = await api("/api/isolation", { method: "POST", body: JSON.stringify({ action, ...(action === "apply" ? { plan_id: state.isolationPlan?.plan_id } : {}) }) });
      state.isolationPlan = action === "preview" ? result : null;
      output.textContent = JSON.stringify(action === "preview" ? result : { status: result.status, scope: result.scope, runtime_protection_verified: result.runtime_protection_verified }, null, 2);
      run.disabled = action !== "preview";
    } catch (error) { state.isolationPlan = null; output.textContent = `Setup required. ${error.message}`; }
    finally { preview.disabled = false; }
  }

  async function api(path, options = {}) {
    if (state.locationRestart) throw new Error($("connection-detail").textContent);
    const headers = new Headers(options.headers || {});
    headers.set("Authorization", `Bearer ${token || ""}`);
    if (state.railInstance) headers.set("X-LLM-Wiki-Rail-Instance", state.railInstance);
    if (options.body && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    const response = await fetch(path, { ...options, headers });
    const contentType = response.headers.get("content-type") || "";
    const payload = contentType.includes("application/json")
      ? await response.json()
      : { error: (await response.text()).trim() || `Request failed (${response.status})` };
    if (payload.restart_required) pauseForLocationRestart(payload);
    if (!response.ok) {
      const message = response.status === 401
        ? "This Studio page is not authorized for the local server. Open the complete current browser link from the launcher for this vault. On Windows use “Launch Decision Studio.cmd”; on macOS use “Launch Decision Studio.command”; on Linux use the documented Python launcher. Keep other vaults and unknown running work open."
        : payload.error || `Request failed (${response.status})`;
      const error = new Error(message);
      error.payload = payload;
      error.status = response.status;
      throw error;
    }
    state.railInstance = response.headers.get("X-LLM-Wiki-Rail-Instance") || state.railInstance;
    return payload;
  }

  function renderProductUpdate() {
    const update = state.update;
    if (!update) return;
    const phase = update.session?.phase || "idle";
    const target = update.offer?.version;
    const targetVersion = target || update.session?.target_version || "verified release";
    const collisionCount = Number(update.session?.collision_count || 0);
    $("update-summary").textContent = phase === "up_to_date"
      ? `Agentic Librarian ${update.installed_version} is up to date.`
      : phase === "review_pending"
        ? `Installed ${update.installed_version} · update ${targetVersion} · ${collisionCount} ${collisionCount === 1 ? "file needs" : "files need"} your review`
        : phase === "ready_to_install"
          ? `Installed ${update.installed_version} · update ${targetVersion} · ready to install · ${collisionCount ? `${collisionCount} file ${collisionCount === 1 ? "review" : "reviews"} complete` : "no file review needed"}`
          : phase === "installed"
            ? `Agentic Librarian ${update.installed_version} is installed.${update.runtime_restart_needed ? " Stop this Studio server and reopen Decision Studio from your Library folder to load the update." : ""}`
            : target
              ? `Installed ${update.installed_version} · verified offer ${target} · ${humanize(phase)}`
              : `Installed ${update.installed_version} · ${humanize(phase)}`;
    const retired = update.session?.retired_assets;
    const retirement = $("update-retired-tools");
    if (retirement) {
      retirement.hidden = !retired || !["review_pending", "ready_to_install", "installed"].includes(phase);
      if (!retirement.hidden) {
        const archived = retired.archived || [], preserved = retired.preserved || [];
        $("update-retired-tools-summary").textContent = `${archived.length} unchanged v1 tool files ${phase === "installed" ? "were" : "will be"} preserved in an inactive archive before their old paths are retired. ${preserved.length} customized or protected files stay unchanged. Upgrade rollback restores the archived originals.${retired.archive_path ? ` Archive: ${retired.archive_path}` : ""}`;
        $("update-retired-tools-files").replaceChildren(...[...archived.map(item => ({...item, outcome: "Archive"})), ...preserved.map(item => ({...item, outcome: "Keep unchanged"}))].map(item => {
          const li = document.createElement("li");
          li.textContent = `${item.outcome}: ${item.path}`;
          return li;
        }));
      }
    }
    const authorization = $("update-authorization-link");
    const browserUrl = update.session?.browser_url;
    authorization.hidden = !(browserUrl && state.updateAuthorizationFallback);
    authorization.href = browserUrl || "#";
    const hasOffer = Boolean(update.offer);
    const hasMatchingStage = Boolean(
      update.staged
      && (!update.offer || update.staged.package_sha256 === update.offer.package_sha256)
    );
    const held = Boolean(update.hold);
    const busy = state.updateLoading || [
      "authorizing",
      "downloading_and_verifying",
      "verifying_selected_package",
      "creating_vault_snapshot",
      "installing"
    ].includes(phase);
    $("update-local-package").hidden = busy || !hasOffer || held || ![
      "update_available",
      "reauthorization_required",
      "authorization_cancelled",
      "error"
    ].includes(phase);
    $("update-local-file").disabled = busy;
    const canInstall = phase === "ready_to_install";
    const snapshots = (update.vault_snapshots || []).filter((item) => item.available);
    const snapshotOptions = $("update-snapshot-options");
    snapshotOptions.hidden = !canInstall || busy;
    $("update-create-snapshot").disabled = busy;
    $("update-snapshot-directory").textContent = update.default_snapshot_directory
      ? `Saved outside this vault in ${update.default_snapshot_directory}`
      : "Saved outside this vault.";
    const restoreOptions = $("update-restore-options");
    restoreOptions.hidden = snapshots.length === 0 || busy;
    const restoreSelect = $("update-restore-snapshot");
    const selectedSnapshot = restoreSelect.value;
    restoreSelect.replaceChildren(...snapshots.map((item) => {
      const option = document.createElement("option");
      option.value = item.snapshot_id;
      option.textContent = `${item.created_at} · before ${item.target_version}`;
      return option;
    }));
    if (snapshots.some((item) => item.snapshot_id === selectedSnapshot)) {
      restoreSelect.value = selectedSnapshot;
    }
    restoreSelect.disabled = busy;
    const actionable = [
      "update_available",
      "authorization_pending",
      "reauthorization_required",
      "verified_staged",
      "review_pending",
      "ready_to_install",
      "held",
      "rolled_back_and_held"
    ].includes(phase);
    $("update-indicator").hidden = !actionable;
    $("settings-update").classList.toggle("has-update", actionable);
    const primaryAction = (() => {
      if (busy) return null;
      if (["idle", "up_to_date", "installed"].includes(phase)) return "check";
      if (["update_available", "reauthorization_required", "authorization_cancelled"].includes(phase)) {
        return "authorize";
      }
      if (phase === "authorization_pending") return "stage";
      if (phase === "verified_staged") return "preview";
      if (phase === "ready_to_install") return "install";
      if (["held", "rolled_back_and_held"].includes(phase)) return "resume";
      if (phase === "error") {
        if (hasMatchingStage) return "preview";
        return hasOffer ? "authorize" : "check";
      }
      return null;
    })();
    document.querySelectorAll("[data-update-action]").forEach((button) => {
      const action = button.dataset.updateAction;
      const secondaryCheck = action === "check"
        && phase === "error"
        && primaryAction !== "check"
        && !busy;
      const recovery = (
        secondaryCheck
        || (action === "cancel" && phase === "authorization_pending" && !busy)
        || (action === "rollback" && update.last_install && phase === "installed" && !busy)
        || (action === "restore" && snapshots.length > 0 && !busy)
      );
      if (action === "check") {
        button.classList.toggle("primary", !secondaryCheck);
        button.classList.toggle("ghost", secondaryCheck);
      }
      button.hidden = action !== primaryAction && !recovery;
      button.disabled = busy;
    });
    $("update-review").hidden = phase !== "review_pending" || busy;
    $("update-review").disabled = busy;
  }

  async function loadProductUpdate() {
    try {
      const previousPhase = state.update?.session?.phase || null;
      state.update = await api("/api/update");
      if (!state.update?.session?.browser_url) {
        state.updateAuthorizationFallback = false;
      }
      const phase = state.update?.session?.phase || "idle";
      if (!state.updateLoading && phase !== previousPhase) {
        const collisionCount = Number(state.update?.session?.collision_count || 0);
        const statusByPhase = {
          authorization_pending: "Patreon authorization is waiting. Continue when you’re ready, or cancel before downloading.",
          reauthorization_required: state.update?.session?.message || "Authorization was interrupted. Continue with Patreon to start again.",
          review_pending: collisionCount
            ? `${collisionCount} ${collisionCount === 1 ? "file needs" : "files need"} your review before installation.`
            : "Some files need your review before installation.",
          ready_to_install: collisionCount
            ? `Your ${collisionCount} ${collisionCount === 1 ? "file review is" : "file reviews are"} complete. The update is ready when you are.`
            : "The update is ready. Install only when you’re ready.",
          installed: "The update is installed. Relaunch Agentic Librarian when you’re ready to use it.",
          up_to_date: "You’re up to date.",
          error: state.update?.session?.error || "The update stopped safely. Choose the available action to try again."
        };
        if (statusByPhase[phase]) $("update-status").textContent = statusByPhase[phase];
      }
      renderProductUpdate();
      if (state.update?.session?.phase === "verified_staged" && !state.updateLoading) {
        await resumeStagedPreview();
      }
    } catch (error) {
      $("update-status").textContent = error.message;
    }
  }

  async function openUpdateDialog() {
    $("update-dialog").hidden = false;
    $("update-backdrop").hidden = false;
    await loadProductUpdate();
    $("update-close").focus();
    const phase = state.update?.session?.phase || "idle";
    const configuration = state.update?.configuration || {};
    if (
      phase === "idle"
      && configuration.channel_configured
      && configuration.trusted_key_count > 0
    ) {
      await runProductUpdate("check");
    }
  }

  function closeUpdateDialog() {
    $("update-dialog").hidden = true;
    $("update-backdrop").hidden = true;
    $("settings-update").focus();
  }

  async function runProductUpdate(action) {
    if (state.updateLoading) return;
    state.updateLoading = true;
    state.updateAuthorizationFallback = false;
    renderProductUpdate();
    $("update-status").textContent = {
      check: "Verifying the signed stable channel…",
      authorize: "Preparing Patreon authorization…",
      stage: "Waiting for authorization, then downloading and verifying…",
      cancel: "Cancelling authorization…",
      preview: "Preparing the update preview…",
      install: "Installing the approved frozen plan…",
      rollback: "Checking receipt-backed rollback safety…",
      restore: "Verifying the snapshot and restoring it to a new vault copy…",
      resume: "Clearing the rejected-release hold…"
    }[action] || "Working…";
    try {
      const request = action === "install"
        ? { create_vault_snapshot: $("update-create-snapshot").checked }
        : action === "restore"
          ? { snapshot_id: $("update-restore-snapshot").value }
          : {};
      const payload = await api(`/api/update/${action}`, {
        method: "POST",
        body: JSON.stringify(request)
      });
      state.update = payload.update;
      const phase = state.update.session?.phase || "complete";
      if (action === "authorize") {
        $("update-status").textContent = "Authorization is ready. Continue with Patreon to approve access.";
      } else if (action === "restore") {
        $("update-status").textContent = `Restored safely to ${payload.result.restored_to}`;
      } else if (action === "install" && payload.result.vault_snapshot?.path) {
        $("update-status").textContent = `Installed. Restorable snapshot saved to ${payload.result.vault_snapshot.path}`;
      } else {
        $("update-status").textContent = phase === "up_to_date"
          ? "You’re up to date."
          : humanize(phase);
      }
      renderProductUpdate();
      if (["preview", "install", "rollback"].includes(action)) await refresh();
    } catch (error) {
      if (error.payload?.update) state.update = error.payload.update;
      $("update-status").textContent = error.message;
      renderProductUpdate();
    } finally {
      state.updateLoading = false;
      renderProductUpdate();
    }
  }

  function openAuthorizationTab(url = "about:blank") {
    try {
      const authorizationTab = window.open(url, "_blank");
      if (authorizationTab) authorizationTab.opener = null;
      return authorizationTab;
    } catch (_error) {
      return null;
    }
  }

  function moveAuthorizationTab(authorizationTab, url) {
    if (!authorizationTab || !url) return false;
    try {
      authorizationTab.location.replace(url);
      return true;
    } catch (_error) {
      try {
        authorizationTab.location.href = url;
        return true;
      } catch (_fallbackError) {
        return false;
      }
    }
  }

  async function postProductUpdate(action, request = {}) {
    const payload = await api(`/api/update/${action}`, {
      method: "POST",
      body: JSON.stringify(request)
    });
    state.update = payload.update;
    renderProductUpdate();
    return payload;
  }

  async function previewStagedUpdate() {
    $("update-status").textContent = "Verified. Preparing the exact changes…";
    const payload = await postProductUpdate("preview");
    const phase = state.update?.session?.phase;
    $("update-status").textContent = phase === "review_pending"
      ? "Some files need your review before installation."
      : "The update is ready. Install only when you’re ready.";
    await refresh();
    return payload;
  }

  async function resumeStagedPreview() {
    if (state.updateLoading) return;
    state.updateLoading = true;
    renderProductUpdate();
    try {
      await previewStagedUpdate();
    } catch (error) {
      if (error.payload?.update) state.update = error.payload.update;
      $("update-status").textContent = error.message;
      renderProductUpdate();
    } finally {
      state.updateLoading = false;
      renderProductUpdate();
    }
  }

  async function continueWithPatreon(action) {
    if (state.updateLoading) return;
    const existingUrl = action === "stage" ? state.update?.session?.browser_url : null;
    const authorizationTab = openAuthorizationTab();
    let authorizationNavigated = false;
    if (existingUrl) authorizationNavigated = moveAuthorizationTab(authorizationTab, existingUrl);
    state.updateLoading = true;
    state.updateAuthorizationFallback = false;
    $("update-status").textContent = existingUrl
      ? "Finish in Patreon. Download begins automatically after approval…"
      : "Preparing Patreon authorization…";
    renderProductUpdate();
    try {
      if (action === "authorize") {
        const authorization = await postProductUpdate("authorize");
        const browserUrl = authorization.result?.browser_url
          || state.update?.session?.browser_url;
        authorizationNavigated = moveAuthorizationTab(authorizationTab, browserUrl);
        state.updateAuthorizationFallback = !authorizationNavigated;
        $("update-status").textContent = authorizationNavigated
          ? "Finish in Patreon. Download begins automatically after approval…"
          : "Your browser blocked the Patreon tab. Open Patreon authorization here; this window will continue automatically.";
        renderProductUpdate();
      } else if (!authorizationNavigated) {
        state.updateAuthorizationFallback = true;
        $("update-status").textContent = "Your browser blocked the Patreon tab. Open Patreon authorization here; this window will continue automatically.";
        renderProductUpdate();
      }
      await postProductUpdate("stage");
      state.updateAuthorizationFallback = false;
      await previewStagedUpdate();
    } catch (error) {
      if (error.payload?.update) state.update = error.payload.update;
      if (!error.payload?.update) {
        try {
          state.update = await api("/api/update");
        } catch (_statusError) {
          // Keep the last known state while the Rail reconnects.
        }
      }
      const phase = state.update?.session?.phase;
      state.updateAuthorizationFallback = [
        "authorization_pending",
        "authorizing",
        "downloading_and_verifying"
      ].includes(phase)
        && Boolean(state.update?.session?.browser_url);
      $("update-status").textContent = ["authorizing", "downloading_and_verifying"].includes(phase)
        ? "Authorization and verification are still in progress. This window will keep checking."
        : error.message;
      if (action === "authorize" && authorizationTab && !authorizationNavigated) {
        try {
          authorizationTab.close();
        } catch (_closeError) {
          // The authorization result remains authoritative if the tab cannot close.
        }
      }
      renderProductUpdate();
    } finally {
      state.updateLoading = false;
      renderProductUpdate();
    }
  }

  async function stageLocalUpdate(file) {
    if (!file || state.updateLoading) return;
    state.updateLoading = true;
    state.updateAuthorizationFallback = false;
    $("update-local-name").textContent = file.name;
    $("update-status").textContent = "Verifying the selected ZIP against the signed release…";
    renderProductUpdate();
    try {
      const payload = await api("/api/update/stage-local", {
        method: "POST",
        headers: { "Content-Type": "application/zip" },
        body: file
      });
      state.update = payload.update;
      await previewStagedUpdate();
    } catch (error) {
      if (error.payload?.update) state.update = error.payload.update;
      $("update-status").textContent = error.message;
      renderProductUpdate();
    } finally {
      state.updateLoading = false;
      $("update-local-file").value = "";
      renderProductUpdate();
    }
  }

  function text(tag, value, className) {
    const node = document.createElement(tag);
    node.textContent = value;
    if (className) node.className = className;
    return node;
  }

  function expansionComponent(componentId) {
    return (state.expansions?.components || state.expansions?.roster || []).find(
      (component) => component.component_id === componentId
    ) || null;
  }

  function normalizedExpansionAction(action) {
    return {
      inspect: "details",
      preview_install: "install",
      preview_adopt: "adopt",
      preview_update: "update",
      preview_repair: "repair",
      preview_recovery: "recover",
      preview_rollback: "rollback"
    }[action] || action;
  }

  function expansionActionLabel(action) {
    return {
      install: "Set up Librarian",
      adopt: "Adopt existing Librarian",
      update: "Update Librarian",
      repair: "Repair Librarian",
      connect: "Connect this Library",
      recover: "Recover interrupted installation",
      rollback: "Roll back Librarian",
      details: "View details"
    }[action] || humanize(action);
  }

  function expansionDisplay(component) {
    return component?.display || component?.catalog || {};
  }

  function expansionCompatibility(component) {
    const detail = component?.compatibility?.detail || component?.compatibility_detail;
    if (typeof detail === "string") return detail.slice(0, 2048);
    const minimum = detail?.minimum || detail?.hermes?.minimum;
    if (!minimum) return "";
    return (detail?.actual
      ? `Hermes ${detail.actual} found; requires ${minimum} or newer.`
      : `Requires Hermes ${minimum} or newer.`).slice(0, 2048);
  }

  function expansionPrerequisite(component) {
    const status = component?.compatibility?.status;
    const labels = {
      setup_required: "Hermes setup required.",
      incompatible: "Hermes is incompatible with this component.",
      invalid_release: "The component release information is invalid."
    };
    if (!labels[status]) return "";
    const next = status === "invalid_release"
      ? "Check the component release information, then choose Refresh roster."
      : "Check the selected Hermes runtime and follow its diagnostic, then choose Refresh roster.";
    return [labels[status], expansionCompatibility(component), next].filter(Boolean).join(" ");
  }

  function expansionFailureDiagnostic(error, action) {
    const payload = error.payload || {};
    const failed = payload.failure_result || {};
    const cleanup = payload.compensation_result || payload.operation_result || {};
    const checks = (failed.checks || []).flatMap(check => {
      if (check.ok === false && (check.message || check.name || check.id)) return [check.message || check.name || check.id];
      return Object.entries(check).filter(([key, value]) => value === false || (key === "native_install_exit" && value > 0) || (key === "status" && value === "failed"))
        .map(([key, value]) => `${humanize(key)}: ${value}`);
    });
    const errors = (failed.errors || []).map(item => typeof item === "string" ? item : item.message).filter(Boolean);
    const next = typeof payload.next_step === "string" ? payload.next_step : payload.next_step?.message;
    return [
      `Original failure (${failed.operation || action || "setup"}): ${error.message}`,
      cleanup.status ? `Cleanup (${cleanup.operation || "compensation"}): ${cleanup.status}` : "",
      payload.failure_receipt_ref ? `Diagnostic receipt: ${payload.failure_receipt_ref}` : "",
      ...checks, ...errors, next
    ].filter(Boolean).map(value => String(value).slice(0, 2048)).join("\n").slice(0, 8192);
  }

  function expansionDiagnosticText(component) {
    const runtime = state.expansions?.hermes_runtime || {};
    const saved = state.expansionDiagnostic?.componentId === (component?.component_id || null) ? state.expansionDiagnostic.text : "";
    return [
      "Librarian setup diagnostic",
      `Library kit: ${state.snapshot?.product?.kit_version || "not reported"}`,
      `Librarian profile: ${component?.available_version || component?.installed_version || "not reported"}`,
      saved ? "Stage: last failed operation" : "Stage: prerequisite check",
      `Hermes executable: ${runtime.command || "not reported"}`,
      `Hermes data root: ${runtime.data_root || "not reported"}`,
      expansionPrerequisite(component) || expansionCompatibility(component)
    ].filter(Boolean).map(value => String(value).slice(0, 1024)).concat(saved ? [saved] : []).join("\n").slice(0, 16384);
  }

  async function copyExpansionDiagnostic() {
    const button = $("copy-expansion-diagnostic");
    const report = $("expansion-diagnostic");
    try {
      await navigator.clipboard.writeText(report.textContent);
      button.textContent = "Copied diagnostic";
    } catch (_error) {
      button.textContent = "Select and copy below";
      report.focus();
      const selection = window.getSelection();
      if (selection && document.createRange) {
        const range = document.createRange();
        range.selectNodeContents(report);
        selection.removeAllRanges(); selection.addRange(range);
      }
    }
  }

  function expansionChangeDescription(change, fallbackAction) {
    const action = change.action || fallbackAction || "change";
    if (action === "declared_path") return `${change.field}: ${JSON.stringify(change.before ?? null)} → ${JSON.stringify(change.after ?? null)} (only after confirmation)`;
    if (action === "preserve_config") {
      const keys = Object.keys(change.keys || {});
      return keys.length
        ? `Preserve approved personal settings · ${keys.join(", ")}`
        : "Use the Librarian distribution defaults";
    }
    if (action === "adopt") {
      const replacements = Array.isArray(change.replace_paths)
        ? change.replace_paths.join(", ")
        : "the declared distribution-owned files";
      return `Adopt existing profile at ${change.path || "the verified Hermes target"} · replace ${replacements}; preserve user-owned state`;
    }
    return `${humanize(action)} · ${change.path || change.target || "Hermes profile"}`;
  }

  function renderExpansionDetail(component, plan = null, action = null) {
    const detail = $("expansion-detail");
    detail.hidden = !component;
    const diagnosticComponent = component || state.expansions?.components?.[0] || state.expansions?.roster?.[0] || null;
    $("expansion-diagnostic").textContent = expansionDiagnosticText(diagnosticComponent);
    $("copy-expansion-diagnostic").textContent = "Copy setup diagnostic";
    if (!component) return;
    const display = expansionDisplay(component);
    $("expansion-detail-role").textContent = display.role || component.kind || "Hermes profile";
    $("expansion-detail-title").textContent = display.name || component.component_id;
    const authority = display.authority || {};
    const authorityText = typeof authority === "string" ? authority : "";
    const may = Array.isArray(authority.may) ? authority.may.join("; ") : "";
    const mayNot = Array.isArray(authority.may_not) ? authority.may_not.join("; ") : "";
    $("expansion-detail-summary").textContent = [
      expansionPrerequisite(component) || expansionCompatibility(component),
      authorityText,
      may ? `May: ${may}.` : "",
      mayNot ? `Will not: ${mayNot}.` : ""
    ].filter(Boolean).join(" ");
    const connection = state.expansions?.connection;
    $("expansion-library-location").hidden = !connection;
    if (connection) {
      $("expansion-outer-library").textContent = connection.outer_library || "Unavailable";
      $("expansion-inner-library").textContent = connection.llm_wiki_root || "Unavailable";
    }
    const changes = [...(plan?.changes || []), ...(plan?.connection_effects || []).map(effect => ({action:"declared_path",...effect}))];
    $("expansion-detail-changes").replaceChildren(...(
      changes.length
        ? changes.map((change) => text(
            "div",
            expansionChangeDescription(change, action),
            "expansion-change"
          ))
        : [text("div", "No installation plan is active.", "expansion-change")]
    ));
    $("expansion-detail-recovery").textContent = plan
      ? (plan.recovery_summary || "Hermes will preserve the current managed profile before an update. Your Default profile is outside this plan.")
      : "The Library will preview the exact Hermes target before asking for confirmation.";
    const confirm = $("expansion-confirm");
    confirm.disabled = !plan?.plan_id || !action || (Boolean(plan?.location_confirmation) && !$("expansion-location-confirmed").checked);
    confirm.textContent = plan?.plan_id && action
      ? `Confirm ${expansionActionLabel(action)}`
      : "Confirm";
    $("expansion-consent-copy").textContent = plan?.plan_id
      ? `Confirmation is bound to plan ${plan.plan_id}. A changed plan must be reviewed again.`
      : "Preview an action to see exactly what Hermes will do.";
  }

  function connectionReadinessText(readiness) {
    if (!readiness) return "";
    const report = readiness.readiness || {};
    const checks = (report.checks || []).map(row => `${row.consumer}: ${row.status}${row.path ? ` · ${row.path}` : ""}${row.reason ? ` · ${row.reason}` : ""}`);
    const cwd = report.profile?.cwd;
    return [
      `Connection: ${String(readiness.connection_state || report.status || "unknown").replaceAll("_", " ")}. ${readiness.message || ""}`,
      `Profile: ${readiness.profile_installed ? "installed/healthy" : "not healthy"}; root CLI: ${readiness.root_resolved ? "resolved" : "not verified"}; enabled skill: ${readiness.skill_available ? "verified" : "not verified"}.`,
      ...checks,
      `Selected profile cwd: ${cwd?.status || "unknown"}${cwd?.configured ? ` · ${cwd.configured}` : ""}${cwd?.reason ? ` · ${cwd.reason}` : ""}.`,
      ...(report.manual_actions || []),
      report.external_dependencies?.scope || "External paths are unverified; review your automation, shortcuts and mounts manually.",
      `Model: ${readiness.model_configuration_state === "unknown" ? "configuration not verified" : readiness.model_configured ? "configured" : "not configured"}; provider/backend access not tested.`,
      report.runtime_restart || ""
    ].filter(Boolean).join("\n");
  }

  function renderExpansions() {
    const roster = $("expansion-roster");
    const components = state.expansions?.components || state.expansions?.roster || [];
    const readiness = state.expansions?.connection;
    $("expansion-readiness").textContent = connectionReadinessText(readiness);
    $("expansion-first-source").hidden = !readiness?.ready_for_walkthrough;

    if (!components.length) {
      roster.replaceChildren(text(
        "p",
        state.expansions?.message || "No compatible profile components are available.",
        "subtle"
      ));
      renderExpansionDetail(null);
      return;
    }
    roster.replaceChildren(...components.map((component) => {
      const display = expansionDisplay(component);
      const card = document.createElement("article");
      card.className = `expansion-card${state.expansionSelected === component.component_id ? " selected" : ""}`;
      const top = document.createElement("div");
      top.className = "expansion-card-top";
      const avatarValue = typeof display.avatar === "object"
        ? display.avatar?.value
        : null;
      const avatar = text("span", avatarValue || (display.name || "?").slice(0, 1), "expansion-avatar");
      avatar.setAttribute("aria-hidden", "true");
      const identity = document.createElement("div");
      identity.className = "expansion-identity";
      identity.append(
        text("strong", display.name || component.component_id),
        text("span", display.role || component.kind || "Hermes profile")
      );
      const blocked = ["incompatible", "setup_required", "invalid_release"].includes(component.compatibility?.status);
      const prerequisiteLabel = component.compatibility?.status === "setup_required"
        ? "Setup required" : "Setup unavailable";
      const version = text(
        "span",
        component.installed_version
          ? `${component.installed_version} installed`
          : `${component.available_version || component.version || "—"} ${blocked ? prerequisiteLabel : "available"}`,
        "status-badge expansion-version"
      );
      version.dataset.status = blocked ? component.compatibility.status : component.status || "available";
      top.append(avatar, identity, version);
      const stats = document.createElement("div");
      stats.className = "expansion-stats";
      (display.capabilities || []).slice(0, 3).forEach((item) => {
        const stat = document.createElement("div");
        stat.className = "expansion-stat";
        stat.append(
          text("strong", typeof item === "string" ? humanize(item) : item.label || "Capability"),
          text("span", typeof item === "string" ? "Available" : item.value || "Included")
        );
        stats.append(stat);
      });
      const uses = document.createElement("ul");
      uses.className = "expansion-uses";
      (display.key_uses || []).slice(0, 3).forEach((value) => uses.append(text("li", value)));
      const actions = document.createElement("div");
      actions.className = "expansion-actions";
      const allowed = (component.allowed_actions || ["details"]).map(normalizedExpansionAction);
      allowed.forEach((action) => {
        const button = text("button", expansionActionLabel(action), ["install", "adopt", "update"].includes(action) ? "primary" : "artifact-button");
        button.type = "button";
        button.disabled = state.expansionsLoading || (action !== "details" && blocked);
        button.addEventListener("click", () => {
          if (action === "details") {
            state.expansionSelected = component.component_id;
            state.expansionPlan = null;
            state.expansionAction = null;
            renderExpansions();
            renderExpansionDetail(component);
          } else {
            previewExpansion(component.component_id, action);
          }
        });
        actions.append(button);
      });
      card.append(top, stats, uses);
      const prerequisite = expansionPrerequisite(component);
      if (prerequisite) card.append(text("p", prerequisite, "subtle expansion-prerequisite"));
      card.append(actions);
      return card;
    }));
    renderExpansionDetail(
      expansionComponent(state.expansionSelected),
      state.expansionPlan,
      state.expansionAction
    );
  }

  async function loadExpansions() {
    if (state.expansionsLoading) return;
    state.expansionsLoading = true;
    $("expansions-status").textContent = "Reading installed profiles and compatibility…";
    try {
      state.expansions = await api("/api/expansions");
      $("expansions-status").textContent = state.expansions.summary || "Roster is current.";
    } catch (error) {
      state.expansions = { components: [], message: error.message };
      state.expansionDiagnostic = { componentId: null, text: expansionFailureDiagnostic(error, "roster") };
      $("expansions-status").textContent = error.message;
    } finally {
      state.expansionsLoading = false;
      renderExpansions();
    }
  }

  async function previewExpansion(componentId, action, refreshLocation = false) {
    $("expansion-location-confirmed").checked = false;
    if (!refreshLocation) {
      $("expansion-binding-mode").value = ["install", "connect"].includes(action) ? "connect" : "preserve";
      $("expansion-replace-connection").checked = false;
      $("expansion-location-confirmed").checked = false;
    }
    state.expansionRequestedAction = action;
    state.expansionsLoading = true;
    state.expansionSelected = componentId;
    state.expansionPlan = null;
    state.expansionAction = null;
    renderExpansions();
    $("expansion-action-status").textContent = `Preparing exact ${humanize(action)} preview…`;
    try {
      const endpoint = action === "rollback"
        ? "/api/expansions/rollback-preview"
        : action === "recover" ? "/api/expansions/recovery-preview"
        : "/api/expansions/preview";
      const payload = await api(endpoint, {
        method: "POST",
        body: JSON.stringify({ component_id: componentId, action,
          ...(!["rollback", "recover", "adopt"].includes(action) && $("expansion-binding-mode").value === "connect" && state.expansions?.connection?.llm_wiki_root
            ? { connection: { confirmed_root: state.expansions.connection.llm_wiki_root, replace: $("expansion-replace-connection").checked } } : {}) })
      });
      state.expansionPlan = payload.plan;
      state.expansionAction = action;
      $("expansion-action-status").textContent = "Review the exact plan, then confirm if it is correct.";
    } catch (error) {
      const payload = error.payload || {};
      if (payload.expansions) state.expansions = payload.expansions;
      state.expansionPlan = null;
      state.expansionAction = null;
      const diagnostic = expansionFailureDiagnostic(error, action);
      state.expansionDiagnostic = { componentId: componentId, text: diagnostic };
      $("expansion-action-status").textContent = diagnostic;
    } finally {
      state.expansionsLoading = false;
      renderExpansions();
    }
  }

  async function confirmExpansion() {
    const component = expansionComponent(state.expansionSelected);
    const plan = state.expansionPlan;
    const action = state.expansionAction;
    if (!component || !plan?.plan_id || !action || (plan.location_confirmation && !$("expansion-location-confirmed").checked)) return;
    state.expansionsLoading = true;
    renderExpansions();
    $("expansion-action-status").textContent = "Asking Hermes to apply the confirmed plan…";
    try {
      const endpoint = action === "rollback"
        ? "/api/expansions/rollback"
        : action === "recover" ? "/api/expansions/recover"
        : "/api/expansions/apply";
      const payload = await api(endpoint, {
        method: "POST",
        body: JSON.stringify({
          component_id: component.component_id,
          plan_id: plan.plan_id,
          ...(["rollback", "recover"].includes(action) ? {} : { action }),
          ...(plan.connection_request ? { connection: plan.connection_request } : {})
        })
      });
      state.expansions = payload.expansions;
      state.expansionPlan = null;
      state.expansionAction = null;
      const result = payload.result;
      if (result?.status && !["succeeded", "no_change"].includes(result.status)) {
        const diagnostic = expansionFailureDiagnostic({
          message: `${result.message || "The confirmed operation remains held."} (${result.status})`,
          payload: { failure_result: result, failure_receipt_ref: result.receipt_ref }
        }, action);
        state.expansionDiagnostic = { componentId: component.component_id, text: diagnostic };
      }
      $("expansion-action-status").textContent = payload.result?.message || "Hermes completed the confirmed operation.";
    } catch (error) {
      const payload = error.payload || {};
      if (payload.expansions) state.expansions = payload.expansions;
      state.expansionPlan = null;
      state.expansionAction = null;
      const diagnostic = expansionFailureDiagnostic(error, action);
      state.expansionDiagnostic = { componentId: component.component_id, text: diagnostic };
      $("expansion-action-status").textContent = diagnostic;
    } finally {
      state.expansionsLoading = false;
      renderExpansions();
    }
  }

  function humanize(value) {
    const words = String(value ?? "")
      .replaceAll("_", " ")
      .replaceAll("-", " ");
    const normalized = words && words === words.toUpperCase()
      ? words.toLowerCase()
      : words;
    return normalized
      .replace(/\b\w/g, (character) => character.toUpperCase());
  }

  function normalizeReference(value) {
    let reference = String(value || "").trim();
    if (reference.startsWith("#")) return reference;
    if (reference.startsWith("[[") && reference.endsWith("]]")) {
      reference = reference.slice(2, -2);
    }
    return reference.split("|")[0].split("#")[0].trim();
  }

  function referenceTitle(value) {
    const original = String(value || "").trim();
    if (original.startsWith("#")) return humanize(original.slice(1));
    const alias = original.startsWith("[[") && original.endsWith("]]" )
      ? original.slice(2, -2).split("|")[1]
      : null;
    if (alias?.trim()) return alias.trim();
    const reference = normalizeReference(original);
    const filename = reference.split("/").filter(Boolean).at(-1) || reference || "Untitled note";
    return humanize(filename.replace(/\.md$/i, ""))
      .replace(/\bAi\b/g, "AI")
      .replace(/\bLlm\b/g, "LLM")
      .replace(/\bApi\b/g, "API")
      .replace(/\bCli\b/g, "CLI")
      .replace(/\bPdf\b/g, "PDF");
  }

  function referenceLayer(value) {
    const reference = normalizeReference(value).toLowerCase();
    if (reference.startsWith("raw/")) return "raw";
    if (reference.startsWith("review/")) return "review";
    if (reference.includes("molecular-zettelkasten")) return "molecular";
    if (reference.startsWith("wiki/")) return "wiki";
    return "neutral";
  }

  function vaultNotePath(path) {
    const locations = state.snapshot?.product?.note_locations;
    if (!locations || locations.library_relative === ".") return path;
    const first = String(path).split("/")[0];
    const normalized = String(path).endsWith(".md") ? path : `${path}.md`;
    return locations.managed_prefixes.includes(first) || locations.root_files.includes(path) || locations.root_files.includes(normalized) ? `${locations.library_relative}/${path}` : path;
  }

  function obsidianHref(path) {
    const vaultName = state.snapshot?.product?.vault_name;
    const paneType = state.snapshot?.product?.presentation?.obsidian_open_mode || "split";
    return vaultName && path
      ? `obsidian://open?vault=${encodeURIComponent(vaultName)}&file=${encodeURIComponent(vaultNotePath(path))}&paneType=${encodeURIComponent(paneType)}`
      : "#";
  }

  function handoffSubjects(subjects = []) {
    const allowed = [
      "collection_id",
      "object_id",
      "revision_id",
      "path",
      "content_sha256"
    ];
    return subjects.map((subject) => Object.fromEntries(
      allowed
        .filter((key) => Object.prototype.hasOwnProperty.call(subject, key))
        .map((key) => [key, subject[key]])
    ));
  }

  function handoffDestination(shape) {
    if (shape === "garden") {
      return (state.snapshot?.knowledge?.collections || []).find(
        (collection) => collection.knowledge_system === "garden"
          && collection.authority_mode === "human"
          && collection.creation_root
      )?.collection_id || null;
    }
    return (state.snapshot?.practice?.molecular_workbench?.creation_capabilities || [])
      .find((capability) => (capability.shapes || []).includes(shape))
      ?.collection_id || null;
  }

  function handoffTitle(subjects, shape) {
    const names = (subjects || [])
      .map((subject) => subject.title || referenceTitle(subject.path))
      .filter(Boolean)
      .slice(0, 2);
    const fallback = shape === "garden" ? "New garden path" : `New ${shape}`;
    return (names.join(" — ") || fallback).replace(/[\\/]/g, " — ").slice(0, 180);
  }

  function handoffOpportunity(item) {
    if (!item) return null;
    return {
      opportunity_id: item.opportunity_id || null,
      kind: item.kind || null,
      policy_hash: item.policy_hash || null,
      subjects: handoffSubjects(item.subjects || []),
      evidence_basis: item.evidence_basis || null,
      reason_codes: item.reason_codes || [],
      model_calls: item.model_calls || 0
    };
  }

  async function startCreationHandoff({
    shape,
    subjects,
    opportunity = null,
    guidingQuestion = null,
    trigger,
    status
  }) {
    const destination = handoffDestination(shape);
    if (!destination || !shape || !subjects?.length) {
      if (status) status.textContent = "Confirm a compatible human-owned creation folder in Settings first.";
      return;
    }
    const previous = trigger?.textContent;
    if (trigger) {
      trigger.disabled = true;
      trigger.textContent = "Preparing Obsidian…";
    }
    if (status) status.textContent = "Checking the current notes and recording this handoff…";
    try {
      const result = await api("/api/handoff", {
        method: "POST",
        body: JSON.stringify({
          destination_collection_id: destination,
          destination_shape: shape,
          title: handoffTitle(subjects, shape),
          idempotency_key: `rail_handoff_${crypto.randomUUID()}`,
          subjects: handoffSubjects(subjects),
          opportunity: handoffOpportunity(opportunity),
          guiding_question: guidingQuestion
        })
      });
      if (status) status.textContent = "Opening a human-authored scaffold in Obsidian.";
      window.location.href = result.obsidian_uri;
    } catch (error) {
      if (status) status.textContent = error.message;
      if (trigger) trigger.disabled = false;
    } finally {
      if (trigger && previous) trigger.textContent = previous;
    }
  }

  function referencePill(value, kind = "note", detail = state.detail) {
    const reference = normalizeReference(value);
    const layer = referenceLayer(reference);
    const interactive = layer === "raw";
    const displayTitle = kind === "report"
      ? "Research report"
      : referenceTitle(value);
    const pill = text(
      interactive ? "button" : "span",
      displayTitle,
      `reference-pill layer-${layer}`
    );
    if (interactive) {
      pill.type = "button";
      pill.addEventListener("click", () => {
        if (!$('companion-popover').hidden) closeCompanionPopover();
        openSourceTarget(reference, pill, detail);
      });
    }
    pill.title = reference || String(value || "");
    pill.setAttribute("aria-label", `${humanize(layer)} ${kind}: ${displayTitle}`);
    return pill;
  }

  function referenceList(values, emptyText, kind = "note", detail = state.detail) {
    const list = document.createElement("div");
    list.className = "reference-pill-list";
    const seen = new Set();
    (values || []).forEach((value) => {
      const key = normalizeReference(value) || String(value || "");
      if (seen.has(key)) return;
      seen.add(key);
      list.append(referencePill(value, kind, detail));
    });
    if (!list.children.length) list.append(text("p", emptyText, "subtle"));
    return list;
  }

  function applyPresentation(presentation = {}) {
    const root = document.documentElement;
    const appName = String(
      presentation.rail_app_name || "Agentic Librarian"
    ).trim() || "Agentic Librarian";
    $("app-name").textContent = appName;
    document.title = appName;
    const colors = {
      "--ai": presentation.rail_ai_color,
      "--human": presentation.rail_human_color,
      "--mixed": presentation.rail_mixed_color,
      "--approve": presentation.rail_approve_color,
      "--revise": presentation.rail_revise_color,
      "--defer": presentation.rail_defer_color,
      "--reject": presentation.rail_reject_color,
    };
    Object.entries(colors).forEach(([property, value]) => {
      if (/^#[0-9a-f]{6}$/i.test(value || "")) root.style.setProperty(property, value);
    });
    document.body.dataset.theme = presentation.rail_theme || "system";
    document.body.dataset.railFont = presentation.rail_font || "system";
    document.body.dataset.railWidth = presentation.rail_width || "focused";
    document.body.dataset.textSize = presentation.rail_text_size || "standard";
    document.body.dataset.density = presentation.rail_density || "comfortable";
    document.body.dataset.contrast = presentation.rail_contrast || "standard";
    document.body.dataset.motion = presentation.rail_motion || "system";
    document.body.dataset.transparency = presentation.rail_transparency || "standard";
    document.body.dataset.provenanceStyle = presentation.rail_provenance_style || "tint-and-label";
    document.body.dataset.actionPalette = presentation.rail_action_palette || "balanced";
    if (state.companionDetail == null) {
      state.companionView = presentation.rail_diff_view === "track-changes" ? "track" : "side";
    }
    if (!state.viewInitialized) {
      const stored = sessionStorage.getItem("llmWikiRailView");
      setRailView(stored || presentation.rail_default_view || "studio", false);
      state.viewInitialized = true;
    }
    renderThemeToggle();
  }

  function setRailView(view, persist = true) {
    const next = ["studio", "companion", "expansions", "dashboard"].includes(view) ? view : "studio";
    state.railView = next;
    document.body.dataset.railView = next;
    if (persist) sessionStorage.setItem("llmWikiRailView", next);
    document.querySelectorAll(".rail-view-tab").forEach((button) => {
      const active = button.dataset.railView === next;
      button.classList.toggle("active", active);
      button.setAttribute("aria-pressed", String(active));
    });
    const surfaceLabels = {
      studio: "DECISION STUDIO",
      companion: "REVIEW COMPANION",
      expansions: "EXPANSIONS",
      dashboard: "DASHBOARD",
    };
    $("review-surface-label").textContent = surfaceLabels[next];
    if (next !== "studio") closeCompanionInbox(false);
    if (next === "expansions" && !state.expansions) loadExpansions();
    window.scrollTo({ top: 0, behavior: document.body.dataset.motion === "reduced" ? "auto" : "smooth" });
  }

  function renderEvidence(payload) {
    const list = $("evidence-list");
    list.replaceChildren();
    const seen = new Set();
    const evidenceSummary = payload.evidence_summary;
    if (evidenceSummary) {
      const summary = document.createElement("article");
      summary.className = "evidence-card evidence-summary-card";
      summary.append(
        text("strong", `${evidenceSummary.verified_claims || 0} claims verified`),
        text("span", `${evidenceSummary.verified_evidence || 0} original-source excerpts checked`),
        text("p", "The research report organizes the work; the captured original sources provide the factual evidence.")
      );
      list.append(summary);
      if (evidenceSummary.origin_report_ref) {
        const report = text("button", "", "evidence-card evidence-action-card");
        report.type = "button";
        report.append(
          text("strong", referenceTitle(evidenceSummary.origin_report_ref)),
          text("span", "Research synthesis · context only"),
          text("p", "Read the report, then follow its claims to the verified original-source excerpts below.")
        );
        report.addEventListener("click", () => openSourceTarget(
          evidenceSummary.origin_report_ref,
          report,
          payload,
          "report"
        ));
        list.append(report);
      }
    }
    (payload.evidence_items || []).forEach((entry) => {
      const source = entry.source || "Evidence source";
      seen.add(source);
      const card = text("button", "", "evidence-card evidence-action-card verified-evidence-card");
      card.type = "button";
      card.append(
        text("strong", entry.source_title || referenceTitle(source)),
        text("span", `${humanize(entry.status || "verified")} · ${humanize(entry.relation || "supports")}`),
        text("p", entry.excerpt || "Verified against the captured original source.")
      );
      card.addEventListener("click", () => openSourceTarget(source, card, payload));
      list.append(card);
    });
    (payload.evidence || []).forEach((entry) => {
      const source = entry.source || "Evidence source";
      if (seen.has(source)) return;
      seen.add(source);
      const card = text("button", "", "evidence-card evidence-action-card");
      card.type = "button";
      card.append(
        text("strong", referenceTitle(source)),
        text("span", `${entry.anchor ? `Anchor: ${entry.anchor}` : "Source-level evidence"} · ${source}`),
        text("p", entry.supports || entry.claim || "Supports the librarian’s reason for pausing.")
      );
      card.addEventListener("click", () => openSourceTarget(source, card, payload));
      list.append(card);
    });
    (payload.proposal?.source_refs || [])
      .filter((source) => !seen.has(source))
      .forEach((source) => {
        const card = text("button", "", "evidence-card evidence-action-card");
        card.type = "button";
        card.append(
          text("strong", referenceTitle(source)),
          text("span", `Proposal source · ${source}`),
          text("p", "Provides factual provenance for the proposed Wiki change.")
        );
        card.addEventListener("click", () => openSourceTarget(source, card, payload));
        list.append(card);
      });
    const agent = payload.proposal?.agent || {};
    const provenance = document.createElement("article");
    provenance.className = "evidence-card provenance-card";
    provenance.append(
      text("strong", "Agent provenance"),
      text(
        "span",
        [agent.integration || agent.host, agent.model, agent.provider]
          .filter(Boolean)
          .join(" · ") || "No agent details were supplied"
      ),
      text("p", "Authorship origin is separate from evidence, verification, and approval.")
    );
    list.append(provenance);
    if (!list.children.length) {
      list.append(text("p", "No evidence details are available.", "subtle"));
    }
  }

  function validationRow(label, status, detail) {
    const row = document.createElement("div");
    row.className = `validation-row ${status}`;
    row.append(
      text("span", status === "pass" ? "✓" : status === "failed" ? "!" : "•", "validation-icon"),
      text("strong", label),
      text("p", detail)
    );
    return row;
  }

  function renderValidation(validation) {
    const view = $("validation-view");
    view.replaceChildren();
    if (!validation || !Object.keys(validation).length) {
      view.append(validationRow("Validation", "warning", "No validation record is available yet."));
      return;
    }
    if (typeof validation.valid === "boolean") {
      view.append(
        validationRow(
          "Proposal structure",
          validation.valid ? "pass" : "failed",
          validation.valid
            ? "Required contracts and deterministic checks passed."
            : "One or more required checks failed."
        )
      );
    }
    if (typeof validation.auto_eligible === "boolean") {
      view.append(
        validationRow(
          "Automatic scope",
          validation.auto_eligible ? "pass" : "warning",
          validation.auto_eligible
            ? "The proposal is inside the configured automatic limits."
            : "Human judgment or a configured limit prevents automatic promotion."
        )
      );
    }
    (validation.issues || []).forEach((issue) => {
      view.append(
        validationRow(
          humanize(issue.code || "Validation issue"),
          issue.code === "VALIDATION_FAILED" ? "failed" : "warning",
          issue.message || issue.path || "Review this check."
        )
      );
    });
    if (!view.children.length) {
      Object.entries(validation).slice(0, 8).forEach(([key, value]) => {
        const detail = Array.isArray(value)
          ? `${value.length} item${value.length === 1 ? "" : "s"}`
          : typeof value === "object" && value !== null
            ? "Recorded in Technical details"
            : String(value);
        view.append(validationRow(humanize(key), "pass", detail));
      });
    }
  }

  function renderMemorySentence(payload) {
    const eligibility = payload.memory;
    const readiness = state.snapshot?.memory?.readiness;
    const detail = $("memory-detail");
    if (!readiness || readiness.status === "off") {
      detail.hidden = false;
      detail.textContent = "Memory is off. This decision remains fully recorded in the vault receipt.";
      return;
    }
    detail.hidden = false;
    const provider = readiness?.provider || "the active memory provider";
    if (!eligibility) {
      detail.textContent = `${provider} is ${humanize(readiness?.status || "not checked")}. Nothing from this case is currently eligible for retention.`;
      return;
    }
    if (eligibility.state !== "eligible") {
      detail.textContent = `${provider} is ${humanize(readiness?.status || "available")}. This ${humanize(eligibility.reason || "routine decision").toLowerCase()} did not create a reusable memory episode; the receipt remains local.`;
      return;
    }
    const scope = eligibility.scope || "this decision";
    const handling = humanize(eligibility.handling || "off");
    const stateLabel = humanize(eligibility.state || "unknown");
    detail.textContent = `${provider}: ${stateLabel}. Handling is ${handling}; feedback scope is ${humanize(scope)}. ${eligibility.reason ? humanize(eligibility.reason) + "." : ""}`;
  }

  function renderFeedbackImpact() {
    const scope = $("scope").value;
    $("feedback-impact").textContent = {
      current: "This feedback affects only the current decision.",
      topic: "If eligible, this may guide future librarian work on this topic.",
      source_type: "If eligible, this may guide future work with this source type.",
      vault: "If eligible, this may become reusable guidance for this vault."
    }[scope] || "The receipt will record exactly how this feedback may be reused.";
  }

  function renderSettings() {
    const documentState = state.settings;
    if (!documentState) return;
    renderComponentSetup();
    const supported = new Set(
      documentState.supported_settings || Object.keys(documentState.values || {})
    );
    document.querySelectorAll("[data-setting]").forEach((field) => {
      const key = field.dataset.setting;
      const current = documentState.values[key];
      if (field.tagName === "SELECT") {
        field.replaceChildren();
        (documentState.options[key] || []).forEach((value) => {
          field.append(new Option(humanize(value), value));
        });
      }
      const effective = documentState.effective[key];
      if (field.tagName === "SELECT" && !field.options.length) {
        field.append(new Option(humanize(current ?? effective ?? "Unavailable"), current ?? effective ?? ""));
      }
      field.value = Array.isArray(current)
        ? current.join("\n")
        : field.type === "color" && !/^#[0-9a-f]{6}$/i.test(current || "")
          ? effective
          : current ?? effective ?? "";
      field.dataset.settingBaseline = JSON.stringify(
        field.tagName === "TEXTAREA"
          ? field.value.split(/\r?\n/).map((item) => item.trim()).filter(Boolean)
          : field.value
      );
      const editable = supported.has(key);
      field.disabled = !editable;
      field.closest("label, .colour-control")?.classList.toggle("setting-unavailable", !editable);
      field.title = editable
        ? ""
        : "Update the kit-owned Schema and Rail files to customize this setting.";
      const hint = document.querySelector(`[data-effective-for="${key}"]`);
      if (hint) {
        hint.textContent = !editable
          ? `Current default: ${humanize(effective ?? current ?? "Unavailable")} · update kit files to change`
          : effective == null ? "" : `Effective: ${humanize(effective)}`;
      }
    });
    const compatibility = documentState.compatibility || { compatible: true };
    const compatibilityNotice = $("settings-compatibility");
    compatibilityNotice.hidden = compatibility.compatible;
    compatibilityNotice.textContent = compatibility.compatible ? "" : compatibility.message;
    const access = documentState.agent_access;
    $("agent-access-status").textContent = access?.status === "setup_required" ? "Setup required. No verified runtime is active." : access?.status === "unverified_runtime" ? "Application restrictions active; runtime protection remains unverified here." : "Standard local execution. Host agents and plugins are outside this setting’s guarantee.";
    const connection = documentState.knowledge_systems?.configuration;
    $("settings-status").textContent = !compatibility.compatible
      ? `${compatibility.missing_settings?.length || 0} newer presentation setting(s) are unavailable in this vault; supported settings can still be applied.`
      : connection?.valid === false
        ? `Connection needs repair: ${connection.issue || "Review the human destination protection map."}`
      : documentState.valid
        ? "Ready. Changes remain local to this vault."
        : `Current note has ${documentState.issues.length} issue(s); invalid values are ignored.`;
    renderSettingsPreview();
    renderSettingsGuideLinks();
    renderBoundarySummary();
    renderThemeToggle();
  }

  function renderBoundarySummary() {
    const target = $("boundary-summary");
    if (!target) return;
    const summary = state.snapshot?.knowledge?.ai_boundaries;
    if (!summary) {
      target.textContent = "Boundary counts become available after the local index is refreshed.";
      return;
    }
    target.replaceChildren(
      text("strong", `${summary.known_indexed_notes || 0} indexed notes`),
      text("span", `${summary.model_eligible || 0} eligible for model context`),
      text("span", `${summary.proposal_requires_explicit_request || 0} require an explicit human request`),
      text("span", `${summary.path_no_read_rules || 0} path no-read rules`),
      text("p", summary.tag_boundary_disclosure || "", "subtle"),
      text("p", summary.guarantee_scope || "", "subtle")
    );
  }

  function adoptionProfileLabel(profileId, fallback) {
    const profile = (state.adoptions?.profiles || []).find(
      (item) => item.profile_id === profileId
    );
    return profile?.public_label || fallback;
  }

  function adoptionRegistration(root) {
    return (state.adoptions?.registrations || []).find(
      (item) => item.source_root === root
        && item.collection?.knowledge_system === "molecular"
    ) || null;
  }

  function renderMolecularAdoptions() {
    const list = $("molecular-adoption-list");
    const status = $("molecular-adoption-status");
    const guide = $("molecular-upgrade-guide");
    if (!list || !status || !guide) return;
    guide.href = obsidianHref("docs/v2/upgrade-from-v1.md");
    guide.hidden = guide.href === "#";
    if (state.adoptionsLoading) {
      status.textContent = "Looking for contained Molecular folders…";
      return;
    }
    list.replaceChildren();
    if (!state.adoptions) return;
    const roots = [...new Set([
      ...(state.adoptions.discovered_roots || []).filter((root) => root !== "."),
      ...(state.adoptions.registrations || [])
        .filter((item) => item.collection?.knowledge_system === "molecular")
        .map((item) => item.source_root)
    ])].sort();
    const sourceLabel = adoptionProfileLabel(
      "molecular-legacy-v1",
      "Molecular Zettelkasten v1"
    );
    const destinationLabel = adoptionProfileLabel(
      "wanderloots-molecular-v2",
      "Molecular Zettelkasten v2"
    );
    roots.forEach((root) => {
      const registration = adoptionRegistration(root);
      const recognition = state.adoptions.recognition?.[root] || null;
      const recognizedProfile = recognition?.selected;
      const ambiguous = !registration && recognition?.status === "ambiguous";
      const creationEnabled = Boolean(registration?.collection?.creation_root);
      const contained = root !== ".";
      const currentLabel = registration
        ? adoptionProfileLabel(registration.collection?.profile_id, sourceLabel)
        : recognizedProfile?.public_label || "Mapping needs confirmation";
      const card = document.createElement("article");
      card.className = "molecular-adoption-root";
      const heading = document.createElement("div");
      heading.className = "molecular-adoption-heading";
      heading.append(
        text("strong", referenceTitle(root === "." ? "Vault root" : root)),
        text(
          "span",
          registration
            ? `In use · ${currentLabel}`
            : ambiguous
              ? "Found · mapping is ambiguous"
              : `Found · ${currentLabel}`,
          registration ? "status-badge success" : "status-badge"
        )
      );
      const path = text("code", root, "molecular-adoption-path");
      const creation = document.createElement("label");
      creation.className = "molecular-creation-choice";
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.checked = creationEnabled;
      checkbox.disabled = creationEnabled || !contained;
      checkbox.setAttribute(
        "aria-label",
        `Allow user-initiated Obsidian creation inside ${root}`
      );
      creation.append(
        checkbox,
        text(
          "span",
          contained
            ? "Allow user-initiated Obsidian creation inside this folder"
            : "Vault-root systems remain read-only in Rail"
        )
      );
      const action = text(
        "button",
        registration ? "Already in use" : "Use now",
        "artifact-button"
      );
      action.type = "button";
      action.disabled = Boolean(registration) || ambiguous;
      checkbox.addEventListener("change", () => {
        if (registration && !creationEnabled) {
          action.disabled = !checkbox.checked;
          action.textContent = checkbox.checked ? "Allow creation" : "Already in use";
        }
      });
      action.addEventListener("click", () => registerMolecularAdoption(
        root,
        checkbox.checked,
        action
      ));
      card.append(
        heading,
        path,
        text(
          "p",
          ambiguous
            ? "Two profiles match equally. Confirm the mapping with the CLI before use; no note was changed."
            : `Use now keeps every note unchanged. Optional upgrades target ${destinationLabel}.`,
          "subtle"
        ),
        creation,
        action
      );
      list.append(card);
    });
    if (!roots.length) {
      list.append(text(
        "p",
        "No compatible Molecular Zettelkasten folder was found in this vault.",
        "subtle"
      ));
    }
    status.textContent = state.adoptions.frontmatter_keys_inspected_locally
      ? "Folder structure and local property names only · note prose was not retained."
      : "Folder structure only · note contents were not opened.";
  }

  async function loadMolecularAdoptions() {
    if (state.adoptionsLoading) return;
    state.adoptionsLoading = true;
    renderMolecularAdoptions();
    try {
      state.adoptions = await api("/api/adoptions");
    } catch (error) {
      $("molecular-adoption-status").textContent = error.message;
    } finally {
      state.adoptionsLoading = false;
      renderMolecularAdoptions();
    }
  }

  async function registerMolecularAdoption(root, enableCreation, trigger) {
    const status = $("molecular-adoption-status");
    trigger.disabled = true;
    status.textContent = enableCreation
      ? "Confirming this contained creation boundary…"
      : "Registering compatibility without editing notes…";
    try {
      await api("/api/adoptions/register", {
        method: "POST",
        body: JSON.stringify({
          source_root: root,
          enable_creation: enableCreation,
          idempotency_key: `rail_adoption_${crypto.randomUUID()}`
        })
      });
      state.adoptions = null;
      await loadMolecularAdoptions();
      status.textContent = enableCreation
        ? "Connected · user-initiated creation is allowed only inside this folder. No notes were edited."
        : "Connected for use now. No notes were edited.";
      await refresh();
      $("molecular-adoption").querySelector("summary")?.focus();
    } catch (error) {
      status.textContent = error.message;
      trigger.disabled = false;
    }
  }

  function renderSettingsGuideLinks() {
    const link = $("settings-guide-obsidian");
    if (!link) return;
    const path = link.dataset.path;
    const vaultName = state.snapshot?.product?.vault_name;
    const paneType = state.snapshot?.product?.presentation?.obsidian_open_mode || "split";
    link.hidden = !(path && vaultName);
    link.href = path && vaultName
      ? `obsidian://open?vault=${encodeURIComponent(vaultName)}&file=${encodeURIComponent(vaultNotePath(path))}&paneType=${encodeURIComponent(paneType)}`
      : "#";
  }

  async function openGuideArtifact(path) {
    const preview = $("settings-guide-preview");
    const obsidianLink = $("settings-guide-obsidian");
    preview.hidden = false;
    preview.replaceChildren(text("p", `Loading ${path}…`, "subtle"));
    try {
      const payload = await api(`/api/artifact?path=${encodeURIComponent(path)}`);
      renderMarkdown(preview, payload.content);
      obsidianLink.dataset.path = path;
      renderSettingsGuideLinks();
      preview.scrollIntoView({ behavior: "smooth", block: "nearest" });
    } catch (error) {
      preview.replaceChildren(text("p", error.message, "warning"));
    }
  }

  function settingFieldValue(key, fallback = "") {
    const field = document.querySelector(`[data-setting="${key}"]`);
    return field?.value || fallback;
  }

  function renderSettingsPreview() {
    const preview = $("settings-colour-preview");
    if (!preview) return;
    const colors = {
      ai: settingFieldValue("rail_ai_color", "#9b8be8"),
      human: settingFieldValue("rail_human_color", "#52b7ad"),
      mixed: settingFieldValue("rail_mixed_color", "#c9a75a"),
      approve: settingFieldValue("rail_approve_color", "#d8ad4b"),
      revise: settingFieldValue("rail_revise_color", "#6f9fd1"),
      defer: settingFieldValue("rail_defer_color", "#8b929c"),
      reject: settingFieldValue("rail_reject_color", "#cf7676"),
    };
    Object.entries(colors).forEach(([key, value]) => {
      const sample = preview.querySelector(`[data-preview="${key}"]`);
      const control = document.querySelector(`[data-control-preview="${key}"]`);
      if (!/^#[0-9a-f]{6}$/i.test(value)) return;
      if (sample && key !== "mixed") sample.style.setProperty("--preview-color", value);
      if (control && key !== "mixed") control.style.setProperty("--control-preview", value);
    });
    preview.style.setProperty("--ai", colors.ai);
    preview.style.setProperty("--human", colors.human);
    document.querySelectorAll('[data-control-preview="mixed"]').forEach((sample) => {
      sample.style.background = `linear-gradient(90deg, ${colors.human} 0 50%, ${colors.ai} 50% 100%)`;
    });
  }

  function setSettingsTab(name) {
    const next = ["general", "appearance", "colours", "components", "advanced", "boundaries", "guide"].includes(name)
      ? name
      : "general";
    $("settings-apply").hidden = next === "components";
    $("settings-cancel").textContent = next === "components" ? "Close" : "Cancel";
    document.querySelectorAll(".settings-tab").forEach((button) => {
      const active = button.dataset.settingsTab === next;
      button.classList.toggle("active", active);
      button.setAttribute("aria-selected", String(active));
      button.tabIndex = active ? 0 : -1;
    });
    document.querySelectorAll("[data-settings-panel]").forEach((panel) => {
      const active = panel.dataset.settingsPanel === next;
      panel.hidden = !active;
      panel.classList.toggle("active", active);
    });
  }

  async function loadSettings() {
    const request = ++state.settingsRequest;
    $("settings-status").textContent = "Loading validated settings…";
    try {
      const settings = await api("/api/settings");
      if (request !== state.settingsRequest) return;
      state.settings = settings;
      renderSettings();
    } catch (error) {
      if (request === state.settingsRequest) $("settings-status").textContent = error.message;
    }
  }

  async function openSettings(tab = "general") {
    const opening = ++state.settingsOpening;
    $("settings-drawer").hidden = false;
    $("settings-backdrop").hidden = false;
    $("settings-toggle").setAttribute("aria-expanded", "true");
    setSettingsTab(tab);
    await Promise.all([loadSettings(), loadProductUpdate()]);
    if (opening !== state.settingsOpening || $("settings-drawer").hidden) return false;
    $("settings-close").focus();
    return true;
  }

  function closeSettings() {
    state.settingsOpening += 1;
    $("settings-drawer").hidden = true;
    $("settings-backdrop").hidden = true;
    $("settings-toggle").setAttribute("aria-expanded", "false");
    $("settings-toggle").focus();
  }

  async function applySettings(event) {
    event.preventDefault();
    if (!state.settings) return;
    const values = {};
    const unset = [];
    const supported = new Set(
      state.settings.supported_settings || Object.keys(state.settings.values || {})
    );
    document.querySelectorAll("[data-setting]").forEach((field) => {
      if (supported.has(field.dataset.setting)) {
        const value = field.tagName === "TEXTAREA"
          ? field.value.split(/\r?\n/).map((item) => item.trim()).filter(Boolean)
          : field.value;
        if (JSON.stringify(value) === field.dataset.settingBaseline) return;
        if (OPTIONAL_EMPTY_SETTINGS.has(field.dataset.setting) && value === "") {
          unset.push(field.dataset.setting);
        } else {
          values[field.dataset.setting] = value;
        }
      }
    });
    await saveSettingsPatch(values, unset, $("settings-status"));
  }

  async function saveSettingsPatch(values, unset = [], status = null) {
    if (!state.settings) await loadSettings();
    if (!state.settings) return;
    $("settings-apply").disabled = true;
    if (status) status.textContent = "Validating and recording settings…";
    try {
      const result = await api("/api/settings", {
        method: "POST",
        body: JSON.stringify({
          values,
          unset,
          expected_sha256: state.settings.sha256,
          idempotency_key: `rail_${crypto.randomUUID()}`,
          actor: "human"
        })
      });
      state.settings = result.settings;
      renderSettings();
      if (status) status.textContent = result.changed
        ? `Applied · receipt ${result.receipt?.receipt_id || "recorded"}.`
        : "No settings changed.";
      await refresh();
    } catch (error) {
      if (error.payload?.settings) {
        state.settings = error.payload.settings;
        renderSettings();
      }
      if (status) status.textContent = error.payload?.stale
        ? "Settings changed elsewhere. The latest values are shown; review and apply again."
        : error.message;
    } finally {
      $("settings-apply").disabled = false;
    }
  }

  function resolvedTheme() {
    const configured = state.settings?.effective?.rail_theme
      || document.body.dataset.theme
      || "system";
    if (configured !== "system") return configured;
    return window.matchMedia?.("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light";
  }

  function renderThemeToggle() {
    const button = $("theme-toggle");
    if (!button) return;
    const next = resolvedTheme() === "dark" ? "light" : "dark";
    button.textContent = next === "light" ? "☀" : "☾";
    button.setAttribute("aria-label", `Use ${next} theme`);
    button.title = `Use ${next} theme`;
    button.disabled = state.settings
      ? !(state.settings.supported_settings || []).includes("rail_theme")
      : false;
  }

  async function toggleTheme() {
    const button = $("theme-toggle");
    button.disabled = true;
    const next = resolvedTheme() === "dark" ? "light" : "dark";
    await saveSettingsPatch({ rail_theme: next });
    renderThemeToggle();
  }

  function dimensionFilteredCases(cases) {
    return cases.filter((item) => {
      const noteType = String(item.display?.note_type || "").toLowerCase();
      const operation = item.display?.operation === "replace" ? "update" : item.display?.operation;
      const contentMatches = state.contentFilter === "all"
        || noteType === state.contentFilter
        || (state.contentFilter === "synthesis" && ["guide", "comparison", "project"].includes(noteType));
      return contentMatches
        && (state.operationFilter === "all" || operation === state.operationFilter)
        && (state.laneFilter === "all" || item.review_lane === state.laneFilter);
    });
  }

  function isActionableCase(item) {
    return item?.status !== "resolved"
      && item?.status !== "deferred"
      && item?.actionable !== false;
  }

  function filteredCases() {
    const cases = dimensionFilteredCases(state.snapshot?.cases || []);
    const filter = state.filter;
    if (filter === "all") return cases;
    if (filter === "needs") return cases.filter(isActionableCase);
    if (filter === "atom") return cases.filter((item) => item.case_type === "molecular_atom");
    if (filter === "molecule") return cases.filter((item) => item.case_type === "molecular_molecule");
    if (filter === "alloy") return cases.filter((item) => item.case_type === "molecular_alloy");
    if (filter === "connection") return cases.filter((item) => ["molecular_connection", "molecular_orphan"].includes(item.case_type));
    if (filter === "contradiction") return cases.filter((item) => item.case_type === "contradiction");
    if (filter === "evidence") return cases.filter((item) => item.new_evidence_count > 0);
    if (filter === "upgrade") return cases.filter((item) => item.case_type === "upgrade_collision");
    if (filter === "resolved") return cases.filter((item) => item.status === "resolved" && (item.updated_age_days == null || item.updated_age_days <= 30));
    return cases.filter((item) => item.status === filter);
  }

  function companionCase() {
    const active = (state.snapshot?.cases || []).filter(isActionableCase);
    return active.find((item) => item.status === "awaiting_review") || active[0] || null;
  }

  function friendlyRunGoal(run) {
    const goal = String(run?.goal || "").trim();
    const reviewDecision = goal.match(/^(approve|reject|defer|modify) Review case\b/i);
    if (reviewDecision) {
      const verb = {
        approve: "Approved",
        reject: "Rejected",
        defer: "Deferred",
        modify: "Updated",
      }[reviewDecision[1].toLowerCase()];
      return `${verb} a Review proposal`;
    }
    if (goal.startsWith("apply proposal")) {
      return run?.verdict === "held"
        ? "Prepared a Wiki proposal"
        : "Applied a Wiki proposal";
    }
    return goal
      .replace(/\b(?:case|receipt|proposal|run)_[a-f0-9]{12,}\b/gi, "a recorded item")
      || "Librarian maintenance";
  }

  function activeDecisionCases() {
    return dimensionFilteredCases(
      (state.snapshot?.cases || []).filter(isActionableCase)
    );
  }

  async function moveCompanion(offset) {
    const cases = activeDecisionCases();
    const position = cases.findIndex((item) => item.case_id === state.selected);
    const next = cases[position + offset];
    if (!next) return;
    await selectCase(next.case_id);
    $(offset < 0 ? "companion-previous" : "companion-next").focus();
  }

  function markdownBody(content) {
    const value = String(content || "");
    if (!value.startsWith("---\n")) return value.trim();
    const end = value.indexOf("\n---\n", 4);
    return end >= 0 ? value.slice(end + 5).trim() : value.trim();
  }

  function inlineMarkdown(tag, value, knowledgeSystem = "wiki", detail = state.detail) {
    const node = document.createElement(tag);
    const pattern = /(\*\*[^*]+\*\*|`[^`]+`|\[\[[^\]]+\]\])/g;
    let cursor = 0;
    String(value || "").replace(pattern, (match, _group, offset) => {
      if (offset > cursor) node.append(document.createTextNode(value.slice(cursor, offset)));
      if (match.startsWith("**")) {
        node.append(text("strong", match.slice(2, -2)));
      } else if (match.startsWith("`")) {
        node.append(text("code", match.slice(1, -1)));
      } else {
        const target = match.slice(2, -2);
        const reference = normalizeReference(target);
        const parts = target.split("|");
        const label = parts.length > 1 ? parts.at(-1) : referenceTitle(target);
        const layer = referenceLayer(reference);
        if (layer === "raw") {
          const link = text("button", label, "rendered-wikilink rendered-source-link");
          link.type = "button";
          link.dataset.reference = reference;
          link.setAttribute("aria-label", `Inspect source evidence: ${label}`);
          link.addEventListener("click", () => openSourceTarget(reference, link, detail));
          node.append(link);
        } else if (layer === "wiki" || (layer === "neutral" && !reference.startsWith("#"))) {
          const link = text("button", label, "rendered-wikilink");
          link.type = "button";
          link.dataset.reference = reference;
          link.dataset.knowledgeSystem = knowledgeSystem;
          link.setAttribute("aria-label", `Open related knowledge note: ${label}`);
          link.addEventListener("click", () => openKnowledgeTarget(
            reference,
            link,
            knowledgeSystem
          ));
          node.append(link);
        } else {
          node.append(text("span", label, "rendered-wikilink"));
        }
      }
      cursor = offset + match.length;
      return match;
    });
    if (cursor < value.length) node.append(document.createTextNode(value.slice(cursor)));
    return node;
  }

  function markdownLines(content) {
    return markdownBody(content)
      .split("\n")
      .map((line) => line.trimEnd())
      .filter((line) => line.trim());
  }

  function markdownLineNode(rawLine, knowledgeSystem = "wiki", detail = state.detail) {
    const line = String(rawLine || "").trimEnd();
    if (/^#{1,3}\s/.test(line)) {
      const level = Math.min(3, line.match(/^#+/)[0].length);
      return inlineMarkdown(`h${level}`, line.replace(/^#{1,3}\s+/, ""), knowledgeSystem, detail);
    }
    if (/^[-*]\s+/.test(line)) {
      return inlineMarkdown("p", `• ${line.replace(/^[-*]\s+/, "")}`, knowledgeSystem, detail);
    }
    if (/^>\s?/.test(line)) {
      return inlineMarkdown("blockquote", line.replace(/^>\s?/, ""), knowledgeSystem, detail);
    }
    return inlineMarkdown("p", line, knowledgeSystem, detail);
  }

  function renderMarkdown(
    container,
    content,
    compareContent = "",
    changeClass = "",
    knowledgeSystem = "wiki",
    detail = state.detail
  ) {
    container.replaceChildren();
    const lines = markdownLines(content);
    if (!lines.length) {
      container.append(text("p", "No existing content. This creates a new page.", "empty-current"));
      return;
    }
    const comparison = new Set(markdownLines(compareContent).map((line) => line.trim()));
    lines.forEach((line) => {
      const node = markdownLineNode(line, knowledgeSystem, detail);
      if (changeClass && !comparison.has(line.trim())) node.classList.add(changeClass);
      container.append(node);
    });
  }

  function noteArtifactPath(path) {
    const reference = normalizeReference(path);
    return /\.[a-z0-9]{1,8}$/i.test(reference) ? reference : `${reference}.md`;
  }

  function caseForKnowledgeTarget(path) {
    const reference = normalizeReference(path);
    return (state.snapshot?.cases || []).find((item) =>
      normalizeReference(item.target) === reference
      && item.status !== "resolved"
    ) || null;
  }

  function closeKnowledgePeek(restoreFocus = true) {
    $("knowledge-peek").hidden = true;
    $("knowledge-peek-backdrop").hidden = true;
    document.body.classList.remove("knowledge-peek-open");
    if (restoreFocus && state.knowledgePeekReturnFocus?.isConnected) {
      state.knowledgePeekReturnFocus.focus();
    }
  }

  function resetKnowledgePeekSourceContext() {
    $("knowledge-peek-original").hidden = true;
    $("knowledge-peek-original").href = "#";
    $("knowledge-peek-evidence").hidden = true;
    $("knowledge-peek-evidence-list").replaceChildren();
    $("knowledge-peek-content-label").hidden = true;
  }

  function revealKnowledgePeek(path, trigger, knowledgeSystem = "wiki") {
    const wasHidden = $("knowledge-peek").hidden;
    if (wasHidden) state.knowledgePeekReturnFocus = trigger || document.activeElement;
    state.knowledgePeekContext = knowledgeSystem;
    $("knowledge-peek").dataset.knowledgeSystem = knowledgeSystem;
    $("knowledge-peek").hidden = false;
    $("knowledge-peek-backdrop").hidden = false;
    document.body.classList.add("knowledge-peek-open");
    $("knowledge-peek-title").textContent = referenceTitle(path);
    if (wasHidden) $("knowledge-peek-close").focus();
  }

  function configureKnowledgePeekObsidian(path) {
    const link = $("knowledge-peek-obsidian");
    const href = obsidianHref(path);
    link.hidden = href === "#";
    link.href = href;
    link.setAttribute("aria-label", `Open ${referenceTitle(path)} in Obsidian`);
  }

  function configureKnowledgePeekOriginal(locator) {
    const link = $("knowledge-peek-original");
    link.hidden = true;
    link.href = "#";
    if (!locator) return;
    try {
      const target = new URL(locator);
      if (!["http:", "https:"].includes(target.protocol)) return;
      link.href = target.href;
      link.hidden = false;
    } catch (_error) {
      // Non-URL locators remain readable in source metadata but are not opened.
    }
  }

  function stableEvidenceObsidianPath(path, context = {}) {
    const anchor = (context.items || [])
      .map((item) => String(item.anchor || "").trim())
      .find((item) => /^#?\^[A-Za-z0-9_-]+$/.test(item) || /^#{1,6}\s+\S/.test(item));
    if (!anchor) return path;
    if (/^#{1,6}\s+/.test(anchor)) {
      return `${path}#${anchor.replace(/^#{1,6}\s+/, "")}`;
    }
    return `${path}#${anchor.replace(/^#/, "")}`;
  }

  function sourceEvidenceLocation(item) {
    if (item.match_status === "ambiguous") {
      return `Appears ${item.match_count} times · compare the surrounding context`;
    }
    const location = item.locations?.[0];
    if (!location) return "Passage locator unavailable · open the full capture";
    const lines = location.line_start === location.line_end
      ? `line ${location.line_start}`
      : `lines ${location.line_start}–${location.line_end}`;
    const basis = item.match_status === "normalized_whitespace"
      ? "whitespace-normalized match"
      : "exact captured match";
    return `${lines} · ${basis}`;
  }

  function renderSourceEvidenceContext(payload, detail, mode) {
    const section = $("knowledge-peek-evidence");
    const list = $("knowledge-peek-evidence-list");
    const context = payload.evidence_context || { items: [], related_sources: [] };
    list.replaceChildren();
    section.hidden = false;
    if (mode === "report") {
      $("knowledge-peek-evidence-title").textContent = "Original evidence behind this report";
      list.append(text(
        "p",
        "This generated synthesis helps organize the question. It is not itself factual proof; inspect the captured original sources below.",
        "subtle"
      ));
      const sources = context.related_sources?.length
        ? context.related_sources
        : detail?.proposal?.source_refs || [];
      list.append(referenceList(sources, "No original sources were exposed for this report.", "source", detail));
      return;
    }
    $("knowledge-peek-evidence-title").textContent = "Evidence from this source";
    if (!(context.items || []).length) {
      list.append(text(
        "p",
        "No exact passage from this source is recorded for the current review. Open the full capture to inspect its broader context.",
        "subtle"
      ));
      return;
    }
    context.items.forEach((item, index) => {
      const card = document.createElement("article");
      card.className = "source-evidence-item";
      card.append(
        text("strong", `Evidence ${index + 1}`),
        text("span", [
          sourceEvidenceLocation(item),
          item.anchor ? `anchor: ${item.anchor}` : ""
        ].filter(Boolean).join(" · "))
      );
      if (item.excerpt) card.append(text("blockquote", item.excerpt));
      if ((item.claim_statements || []).length) {
        const claims = document.createElement("ul");
        claims.className = "source-evidence-claims";
        item.claim_statements.forEach((statement) => {
          claims.append(text("li", `Supports: ${statement}`));
        });
        card.append(claims);
      }
      list.append(card);
    });
  }

  async function pendingKnowledgeDetail(item) {
    const detail = await api(`/api/cases/${encodeURIComponent(item.case_id)}`);
    const target = normalizeReference(item.target);
    const change = (detail.proposed_changes || []).find(
      (candidate) => normalizeReference(candidate.path) === target
    );
    const reviewPath = (detail.artifact_refs?.review || []).find(
      (path) => String(path).startsWith("Review/")
    );
    return { detail, change, reviewPath };
  }

  async function openKnowledgePeek(path, trigger, knowledgeSystem = "wiki") {
    const artifactPath = noteArtifactPath(path);
    const item = caseForKnowledgeTarget(artifactPath);
    const context = KNOWLEDGE_PEEK_CONTEXTS[knowledgeSystem]
      || KNOWLEDGE_PEEK_CONTEXTS.wiki;
    resetKnowledgePeekSourceContext();
    revealKnowledgePeek(path, trigger, knowledgeSystem);
    $("knowledge-peek-kind").textContent = item
      ? context.pendingKind
      : context.approvedKind;
    $("knowledge-peek-status").textContent = item
      ? context.pendingStatus
      : context.approvedStatus;
    $("knowledge-peek-content").replaceChildren(
      text("p", "Loading note…", "subtle")
    );
    const review = $("knowledge-peek-review");
    review.hidden = !item;
    review.dataset.caseId = item?.case_id || "";
    configureKnowledgePeekObsidian(artifactPath);
    try {
      if (item) {
        const pending = await pendingKnowledgeDetail(item);
        const content = pending.change?.content;
        if (!content) throw new Error("The proposed note is unavailable.");
        renderMarkdown($("knowledge-peek-content"), content, "", "", knowledgeSystem, pending.detail);
        if (pending.reviewPath) configureKnowledgePeekObsidian(pending.reviewPath);
      } else {
        const payload = await api(
          `/api/artifact?path=${encodeURIComponent(artifactPath)}`
        );
        renderMarkdown($("knowledge-peek-content"), payload.content, "", "", knowledgeSystem, state.detail);
        configureKnowledgePeekObsidian(payload.path);
      }
    } catch (error) {
      $("knowledge-peek-kind").textContent = "LINK UNAVAILABLE";
      $("knowledge-peek-status").textContent = error.message;
      $("knowledge-peek-content").replaceChildren(
        text("p", "The Librarian did not guess at an unresolved target.", "warning")
      );
      $("knowledge-peek-obsidian").hidden = true;
    }
  }

  async function sourceArtifact(path, detail) {
    const artifactPath = noteArtifactPath(path);
    const caseId = detail?.case?.case_id;
    const query = `/api/artifact?path=${encodeURIComponent(artifactPath)}`
      + (caseId ? `&case=${encodeURIComponent(caseId)}` : "");
    return api(query);
  }

  async function openSourcePeek(path, trigger, detail = state.detail, modeHint = null) {
    const artifactPath = noteArtifactPath(path);
    const reportRefs = detail?.artifact_refs?.report || [];
    const inferredMode = reportRefs.map(noteArtifactPath).includes(artifactPath)
      ? "report"
      : "source";
    const mode = modeHint || inferredMode;
    const context = KNOWLEDGE_PEEK_CONTEXTS[mode] || KNOWLEDGE_PEEK_CONTEXTS.source;
    revealKnowledgePeek(artifactPath, trigger, mode);
    resetKnowledgePeekSourceContext();
    $("knowledge-peek-kind").textContent = context.approvedKind;
    $("knowledge-peek-status").textContent = context.approvedStatus;
    $("knowledge-peek-review").hidden = true;
    $("knowledge-peek-content").replaceChildren(text("p", "Loading source…", "subtle"));
    try {
      const payload = await sourceArtifact(artifactPath, detail);
      const effectiveMode = payload.evidence_context?.mode || mode;
      const effectiveContext = KNOWLEDGE_PEEK_CONTEXTS[effectiveMode] || context;
      $("knowledge-peek-kind").textContent = effectiveContext.approvedKind;
      $("knowledge-peek-status").textContent = effectiveContext.approvedStatus;
      $("knowledge-peek-title").textContent = effectiveMode === "report"
        ? "Research report"
        : payload.source?.title || referenceTitle(payload.path);
      renderSourceEvidenceContext(payload, detail, effectiveMode);
      $("knowledge-peek-content-label").textContent = effectiveMode === "report"
        ? "FULL REPORT"
        : "FULL CAPTURE";
      $("knowledge-peek-content-label").hidden = false;
      renderMarkdown($("knowledge-peek-content"), payload.content, "", "", "wiki", detail);
      configureKnowledgePeekObsidian(stableEvidenceObsidianPath(
        payload.path,
        payload.evidence_context
      ));
      configureKnowledgePeekOriginal(payload.source?.locator);
    } catch (error) {
      $("knowledge-peek-kind").textContent = "SOURCE UNAVAILABLE";
      $("knowledge-peek-status").textContent = error.message;
      $("knowledge-peek-evidence").hidden = true;
      $("knowledge-peek-content").replaceChildren(
        text("p", "The source was not opened outside the Librarian’s current access policy.", "warning")
      );
      $("knowledge-peek-obsidian").hidden = true;
      $("knowledge-peek-original").hidden = true;
    }
  }

  async function openSourceTarget(
    path,
    trigger,
    detail = state.detail,
    modeHint = null
  ) {
    const artifactPath = noteArtifactPath(path);
    if (state.clientSurface !== "obsidian") {
      await openSourcePeek(artifactPath, trigger, detail, modeHint);
      return;
    }
    try {
      const payload = await sourceArtifact(artifactPath, detail);
      window.location.href = obsidianHref(stableEvidenceObsidianPath(
        payload.path,
        payload.evidence_context
      ));
    } catch (_error) {
      await openSourcePeek(artifactPath, trigger, detail, modeHint);
    }
  }

  async function resolveKnowledgeReference(path, knowledgeSystem = "wiki") {
    const reference = normalizeReference(path);
    if (knowledgeSystem === "wiki" && reference.startsWith("Wiki/")) {
      return noteArtifactPath(reference);
    }
    const payload = await api(
      `/api/knowledge/resolve?system=${encodeURIComponent(knowledgeSystem)}`
      + `&ref=${encodeURIComponent(reference)}`
    );
    return payload.path;
  }

  function showUnavailableKnowledgePeek(path, trigger, error, knowledgeSystem = "wiki") {
    revealKnowledgePeek(path, trigger, knowledgeSystem);
    $("knowledge-peek-kind").textContent = "LINK UNAVAILABLE";
    $("knowledge-peek-status").textContent = error.message;
    $("knowledge-peek-content").replaceChildren(
      text("p", "The Librarian did not guess at an unresolved target.", "warning")
    );
    $("knowledge-peek-review").hidden = true;
    $("knowledge-peek-obsidian").hidden = true;
  }

  async function openKnowledgeTarget(path, trigger, knowledgeSystem = "wiki") {
    let artifactPath;
    try {
      artifactPath = await resolveKnowledgeReference(path, knowledgeSystem);
    } catch (error) {
      showUnavailableKnowledgePeek(path, trigger, error, knowledgeSystem);
      return;
    }
    if (state.clientSurface !== "obsidian") {
      await openKnowledgePeek(artifactPath, trigger, knowledgeSystem);
      return;
    }
    const item = caseForKnowledgeTarget(artifactPath);
    try {
      if (item) {
        const pending = await pendingKnowledgeDetail(item);
        if (!pending.reviewPath) throw new Error("The Review note is unavailable.");
        window.location.href = obsidianHref(pending.reviewPath);
        return;
      }
      const payload = await api(
        `/api/artifact?path=${encodeURIComponent(artifactPath)}`
      );
      window.location.href = obsidianHref(payload.path);
    } catch (_error) {
      await openKnowledgePeek(artifactPath, trigger, knowledgeSystem);
    }
  }

  function unifiedTrackDiff(currentContent, proposedContent) {
    const current = markdownLines(currentContent);
    const proposed = markdownLines(proposedContent);
    const operations = [];
    if (current.length * proposed.length > 250000) {
      let prefix = 0;
      while (prefix < current.length && prefix < proposed.length && current[prefix] === proposed[prefix]) prefix += 1;
      let currentEnd = current.length - 1;
      let proposedEnd = proposed.length - 1;
      while (currentEnd >= prefix && proposedEnd >= prefix && current[currentEnd] === proposed[proposedEnd]) {
        currentEnd -= 1;
        proposedEnd -= 1;
      }
      current.slice(0, prefix).forEach((line) => operations.push({ type: "unchanged", line }));
      current.slice(prefix, currentEnd + 1).forEach((line) => operations.push({ type: "removed", line }));
      proposed.slice(prefix, proposedEnd + 1).forEach((line) => operations.push({ type: "added", line }));
      proposed.slice(proposedEnd + 1).forEach((line) => operations.push({ type: "unchanged", line }));
      return operations;
    }
    const lengths = Array.from({ length: current.length + 1 }, () => Array(proposed.length + 1).fill(0));
    for (let i = current.length - 1; i >= 0; i -= 1) {
      for (let j = proposed.length - 1; j >= 0; j -= 1) {
        lengths[i][j] = current[i] === proposed[j]
          ? lengths[i + 1][j + 1] + 1
          : Math.max(lengths[i + 1][j], lengths[i][j + 1]);
      }
    }
    let i = 0;
    let j = 0;
    while (i < current.length && j < proposed.length) {
      if (current[i] === proposed[j]) {
        operations.push({ type: "unchanged", line: current[i] });
        i += 1;
        j += 1;
      } else if (lengths[i + 1][j] >= lengths[i][j + 1]) {
        operations.push({ type: "removed", line: current[i] });
        i += 1;
      } else {
        operations.push({ type: "added", line: proposed[j] });
        j += 1;
      }
    }
    while (i < current.length) operations.push({ type: "removed", line: current[i++] });
    while (j < proposed.length) operations.push({ type: "added", line: proposed[j++] });
    return operations;
  }

  function renderUnifiedTrackChanges(container, currentContent, proposedContent) {
    container.replaceChildren();
    const operations = unifiedTrackDiff(currentContent, proposedContent);
    if (!operations.length) {
      container.append(text("p", "No textual change is present in this proposal.", "empty-current"));
      return;
    }
    operations.forEach((operation) => {
      const node = markdownLineNode(operation.line);
      node.classList.add("track-line");
      if (operation.type !== "unchanged") {
        node.classList.add(operation.type);
        node.setAttribute("aria-label", `${humanize(operation.type)}: ${node.textContent}`);
      }
      container.append(node);
    });
  }

  function renderCompanionMetadata(payload) {
    const container = $("companion-metadata");
    container.replaceChildren();
    if (payload?.case?.case_type === "upgrade_collision") {
      container.append(
        text("span", "Member customization", "metadata-chip origin human"),
        text("span", "Upgrade decision", "metadata-chip knowledge-shape")
      );
      return;
    }
    const display = payload?.display || {};
    if (display.origin) {
      const origin = String(display.origin).toLowerCase();
      container.append(text("span", `${humanize(origin)} origin`, `metadata-chip origin ${origin}`));
    }
    if (display.maturity) {
      container.append(text("span", humanize(display.maturity), `metadata-chip maturity ${display.maturity}`));
    }
    if (display.knowledge_shape) {
      container.append(text("span", humanize(display.knowledge_shape), "metadata-chip knowledge-shape"));
    }
    (display.topics || []).slice(0, 3).forEach((topic) => {
      container.append(referencePill(topic, "topic"));
    });
    (display.tags || []).slice(0, 3).forEach((tag) => {
      container.append(text("span", String(tag).replace(/^#/, ""), "metadata-chip tag"));
    });
  }

  function decisionFlowNode(card) {
    const container = document.createElement("div");
    container.className = "decision-flow popover-flow";
    container.setAttribute("aria-label", "Why this needs review");
    const icons = { trigger: "!", evidence: "◎", risk: "△", suggestion: "→" };
    ["trigger", "evidence", "risk", "suggestion"].forEach((key, index) => {
      const value = card?.decision_flow?.[key];
      if (!value) return;
      const step = document.createElement("article");
      step.className = "flow-step";
      const heading = document.createElement("div");
      heading.className = "flow-step-heading";
      const icon = text("span", icons[key] || String(index + 1), "flow-icon");
      icon.setAttribute("aria-hidden", "true");
      heading.append(icon, text("span", value.label || humanize(key), "flow-label"));
      step.append(
        heading,
        text("strong", value.headline || value.label),
        text("span", value.detail || "")
      );
      container.append(step);
    });
    return container;
  }

  const LENS_PRESENTATION = {
    create: {
      heading: "Review the page that will be created",
      proposalLabel: "NEW WIKI PAGE",
    },
    update: {
      heading: "Compare the approved page and proposed update",
      proposalLabel: "PROPOSED UPDATE",
    },
    document: {
      heading: "Review each affected section",
      proposalLabel: "PROPOSED DOCUMENT UPDATE",
    },
    contradiction: {
      heading: "Compare the claims and proposed resolution",
      proposalLabel: "PROPOSED RESOLUTION",
    },
    overlap: {
      heading: "Compare the closest page and proposed knowledge",
      proposalLabel: "POSSIBLE NEW PAGE",
    },
    atom: {
      heading: "Decide how this idea should enter your learning system",
      proposalLabel: "CANDIDATE ATOM",
    },
    molecule: {
      heading: "Review the proposed connection between ideas",
      proposalLabel: "CANDIDATE MOLECULE",
    },
    alloy: {
      heading: "Review the synthesis and its component knowledge",
      proposalLabel: "CANDIDATE ALLOY",
    },
    orphan: {
      heading: "Review the suggested home for this disconnected idea",
      proposalLabel: "SUGGESTED CONNECTION",
    },
    upgrade: {
      heading: "Compare your current file with the shipped update",
      proposalLabel: "SHIPPED UPDATE",
    },
  };

  function renderCompanionChange(payload) {
    const view = $("companion-change-view");
    view.replaceChildren();
    const changes = payload?.proposed_changes || [];
    const card = payload?.case?.review_card || {};
    const migration = payload?.case?.case_type === "upgrade_collision";
    const comparisonAvailable = changes.some((change) => change.comparison_path
      && change.comparison_path !== "Previous proposal revision");
    const lens = migration
      ? "upgrade"
      : comparisonAvailable
        ? "overlap"
        : (card.lens || "update");
    const presentation = LENS_PRESENTATION[lens] || LENS_PRESENTATION.update;
    const surface = $("companion-change-view").closest(".adaptive-review-surface");
    surface.dataset.lens = lens;
    $("companion-change-heading").textContent = presentation.heading;
    $("companion-change-rationale").textContent = card.decision_flow?.evidence?.detail
      || card.summary
      || "Review the exact content that will change.";
    if (state.companionChangeIndex >= changes.length) state.companionChangeIndex = 0;
    if (changes.length > 1) {
      const selector = document.createElement("select");
      selector.className = "change-selector";
      selector.setAttribute("aria-label", "Proposed file or section");
      changes.forEach((change, index) => {
        const option = new Option(
          `${index + 1} of ${changes.length} · ${humanize(change.operation)} · ${referenceTitle(change.path)}`,
          String(index)
        );
        option.title = change.path;
        selector.append(option);
      });
      selector.value = String(state.companionChangeIndex);
      selector.addEventListener("change", () => {
        state.companionChangeIndex = Number(selector.value);
        renderCompanionChange(payload);
      });
      view.append(selector);
    }
    const first = changes[state.companionChangeIndex];
    if (!first) {
      view.append(text("p", "No rendered proposal is available. Open the Dashboard for the technical record.", "subtle"));
      return;
    }
    const current = first.current_content || "";
    const proposed = first.content || "";
    const isCreation = first.operation === "create" && !current && !first.comparison_path;
    $("companion-view-modes").hidden = isCreation;
    const contradiction = payload?.payload?.contradiction;
    if (lens === "contradiction" && Array.isArray(contradiction?.claims)) {
      const claims = document.createElement("div");
      claims.className = "claim-grid";
      contradiction.claims.slice(0, 3).forEach((claim, index) => {
        const claimCard = document.createElement("article");
        claimCard.className = "claim-card";
        claimCard.append(
          text("p", `CLAIM ${String.fromCharCode(65 + index)}`, "rendered-label"),
          text("strong", claim.text || "Claim text unavailable"),
          text("span", claim.source || "Source unavailable")
        );
        claims.append(claimCard);
      });
      view.append(claims);
    }
    if (state.companionView === "track") {
      const track = document.createElement("article");
      track.className = `rendered-note ${payload.display?.origin || "ai"}`;
      track.append(text("p", "TRACKED CHANGE", "rendered-label"));
      const trackedBody = document.createElement("div");
      trackedBody.className = "rendered-markdown tracked-change";
      renderUnifiedTrackChanges(trackedBody, current, proposed);
      track.append(trackedBody);
      view.append(track);
      return;
    }
    const grid = document.createElement("div");
    grid.className = `compare-grid lens-${lens}`;
    const currentCard = document.createElement("article");
    const currentOrigin = String(first.current_origin || "unknown").toLowerCase();
    const previousProposal = first.comparison_path === "Previous proposal revision";
    currentCard.className = `rendered-note ${currentOrigin}${previousProposal ? "" : " current-approved"}`;
    const currentLabel = migration
      ? "YOUR CURRENT FILE · MEMBER VERSION"
      : previousProposal
      ? `PREVIOUS PROPOSAL · ${humanize(currentOrigin)} · NOT APPROVED`
      : first.comparison_path
      ? `CLOSEST WIKI MATCH · ${humanize(currentOrigin)} · APPROVED`
      : current
        ? `CURRENT WIKI · ${humanize(currentOrigin)} · APPROVED`
        : "CURRENT WIKI";
    currentCard.append(text("p", currentLabel, "rendered-label"));
    if (first.comparison_path && !previousProposal) {
      const comparisonReference = document.createElement("div");
      comparisonReference.className = "rendered-path";
      comparisonReference.append(referencePill(first.comparison_path));
      currentCard.append(comparisonReference);
    }
    const currentBody = document.createElement("div");
    currentBody.className = "rendered-markdown";
    renderMarkdown(currentBody, current, proposed, current ? "removed" : "");
    currentCard.append(currentBody);
    const proposedCard = document.createElement("article");
    const origin = String(payload.display?.origin || "ai").toLowerCase();
    proposedCard.className = `rendered-note ${origin} proposed-card`;
    proposedCard.append(text(
      "p",
      migration
        ? presentation.proposalLabel
        : `${presentation.proposalLabel} · ${humanize(origin)}`,
      "rendered-label"
    ));
    const proposedBody = document.createElement("div");
    proposedBody.className = "rendered-markdown";
    renderMarkdown(proposedBody, proposed, current, current ? "added" : "");
    proposedCard.append(proposedBody);
    if (isCreation) {
      grid.classList.add("single-proposal");
      grid.append(proposedCard);
    } else {
      grid.append(currentCard, proposedCard);
    }
    view.append(grid);
  }

  function selectCompanionDecision(option) {
    state.companionDecision = option;
    document.querySelectorAll(".decision-option").forEach((button) => {
      button.classList.toggle("selected", button.dataset.optionId === option.id);
      button.setAttribute("aria-pressed", String(button.dataset.optionId === option.id));
    });
    $("companion-consequence").textContent = option.description || "The decision will be recorded against this exact revision.";
    $("companion-feedback").placeholder = option.tone === "rewrite"
      ? "Explain this idea in your own words. The AI draft stays preserved; your revision becomes mixed-origin…"
      : option.action === "modify"
        ? "Describe the bounded revision you want…"
        : "Optional: explain your choice…";
    const panel = $("companion-feedback").closest(".decision-panel");
    panel.classList.toggle("rewrite-mode", option.tone === "rewrite");
    $("companion-feedback-label").textContent = option.tone === "rewrite"
      ? "Rewrite this idea in your own words"
      : option.action === "modify"
        ? "What should the librarian revise?"
        : "Optional feedback";
    $("companion-confirm").dataset.tone = option.tone || "neutral";
    $("companion-confirm").textContent = `Confirm ${option.label}`;
    updateCompanionConfirm();
  }

  function updateCompanionConfirm() {
    const option = state.companionDecision;
    const payload = state.companionDetail;
    const locked = Boolean(payload?.case?.interaction_guard?.locked);
    const overlapChoice = payload?.case?.review_card?.choice_type === "overlap"
      && option?.id === "update_existing";
    const requiresFeedback = option?.action === "modify"
      && payload?.case?.status !== "stale"
      && !option?.feedback
      && !overlapChoice;
    $("companion-confirm").disabled = !option || locked
      || (requiresFeedback && !$("companion-feedback").value.trim());
  }

  function renderCompanionDecisions(payload) {
    const container = $("companion-decision-options");
    container.replaceChildren();
    const options = payload?.case?.review_card?.decision_options || [];
    options.forEach((option) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "decision-option";
      button.dataset.optionId = option.id;
      button.dataset.tone = option.tone || "neutral";
      button.setAttribute("aria-pressed", "false");
      button.append(text("strong", option.label), text("span", option.description || ""));
      button.addEventListener("click", () => selectCompanionDecision(option));
      container.append(button);
    });
    const card = payload?.case?.review_card || {};
    if (card.choice_type === "overlap" && (card.overlap_candidates || []).length > 1) {
      const select = document.createElement("select");
      select.id = "companion-overlap-target";
      select.setAttribute("aria-label", "Existing Wiki page to update");
      select.append(new Option("Choose the existing page to update…", ""));
      card.overlap_candidates.forEach((path) => select.append(new Option(path, path)));
      container.append(select);
    }
    state.companionDecision = null;
    $("companion-feedback").closest(".decision-panel").classList.remove("rewrite-mode");
    $("companion-feedback-label").textContent = "Optional feedback";
    $("companion-confirm").disabled = true;
    delete $("companion-confirm").dataset.tone;
    $("companion-confirm").textContent = "Confirm decision";
    $("companion-consequence").textContent = "Select one action to see exactly what it will do.";
  }

  function renderCompanionInbox() {
    const cases = activeDecisionCases();
    const list = $("companion-inbox-list");
    list.replaceChildren();
    cases.forEach((item, index) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = `companion-inbox-item${item.case_id === state.selected ? " selected" : ""}`;
      button.append(
        text("strong", item.review_card?.title || item.target),
        text("span", `${index + 1} of ${cases.length} · ${item.review_card?.attention?.headline || humanize(item.case_type)}`)
      );
      button.addEventListener("click", async () => {
        await selectCase(item.case_id);
        renderCompanionInbox();
      });
      list.append(button);
    });
  }

  function inboxAvailability(connected, snapshot) {
    if (!connected || !snapshot) return {
      title: snapshot ? "Inbox connection paused" : "Inbox not verified",
      description: snapshot ? "The current inbox has not been verified. Any review shown is from the last connected snapshot; your unsent feedback stays here." : "Waiting for an authenticated connection before checking your reviews."
    };
    if (!Number.isSafeInteger(snapshot.review?.active_cases) || snapshot.review.active_cases < 0) return {
      title: "Inbox status not verified", description: "The current review count is unavailable. Refresh the connection before treating the inbox as empty."
    };
    if (snapshot.review.active_cases > 0) return {
      title: "No review selected",
      description: "Choose a review from the connected inbox or adjust the current view."
    };
    return {title: "All caught up", description: "The connected inbox reports no active review."};
  }

  function renderInboxAvailability() {
    const availability = inboxAvailability(state.connected, state.snapshot);
    $("companion-empty-title").textContent = availability.title;
    $("companion-empty-description").textContent = availability.description;
    if ((!state.connected || !state.snapshot) && $("companion-review").hidden) {
      $("compact-review-context").textContent = "Inbox not verified";
      $("companion-position").textContent = "—";
    }
  }

  function renderCompanion() {
    renderInboxAvailability();
    const selectedItem = state.selected
      ? (state.snapshot?.cases || []).find((candidate) => candidate.case_id === state.selected)
      : null;
    const item = isActionableCase(selectedItem)
      ? selectedItem
      : companionCase();
    const payload = state.companionDetail?.case?.case_id === item?.case_id
      ? state.companionDetail
      : null;
    const empty = $("companion-empty");
    const review = $("companion-review");
    const confirmation = state.snapshot?.review?.last_confirmation || {};
    $("companion-status").textContent = confirmation.headline
      ? `${confirmation.headline} · ${confirmation.detail}${confirmation.receipt_id ? ` · ${confirmation.receipt_id}` : ""}`
      : "";
    renderCompanionInbox();
    empty.hidden = Boolean(item);
    review.hidden = !item;
    if (!item) {
      const verified = state.connected && Number.isSafeInteger(state.snapshot?.review?.active_cases);
      $("compact-review-context").textContent = verified ? (state.snapshot.review.active_cases ? "No review selected" : "Nothing needs your decision") : "Inbox not verified";
      $("companion-position").textContent = verified ? "0 of 0" : "—";
      $("companion-previous").disabled = true;
      $("companion-next").disabled = true;
      return;
    }
    const cases = activeDecisionCases();
    const position = cases.findIndex((candidate) => candidate.case_id === item.case_id);
    $("companion-position").textContent = position >= 0
      ? `${position + 1} of ${cases.length}`
      : `0 of ${cases.length}`;
    $("companion-previous").disabled = position <= 0;
    $("companion-next").disabled = position < 0 || position >= cases.length - 1;
    const card = item.review_card || {};
    const attention = card.attention || {};
    const guard = item.interaction_guard || {};
    $("companion-attention").textContent = attention.headline
      ? `Why review · ${attention.headline}`
      : "Why review · Human approval is required";
    $("companion-question").textContent = card.question || "Should this change enter the Wiki?";
    $("companion-title").textContent = card.title || item.target;
    $("companion-summary").textContent = card.recommendation?.detail
      || attention.detail
      || card.summary
      || "Review the proposed change and its sources.";
    $("compact-review-context").textContent = guard.locked
      ? "Obsidian edit waiting to sync"
      : `${humanize(card.lens || item.case_type)} review · exact revision ${item.case_revision}`;
    const guardNode = $("companion-guard");
    guardNode.hidden = !guard.locked;
    guardNode.replaceChildren();
    if (guard.locked) {
      const copy = document.createElement("div");
      copy.append(
        text("strong", "Obsidian changes detected"),
        text("span", guard.message || "Prepare the edited Markdown as a new exact revision before deciding in Rail.")
      );
      guardNode.append(copy);
      if (guard.state === "markdown_pending") {
        const sync = text("button", "Prepare edited revision", "artifact-button");
        sync.type = "button";
        sync.addEventListener("click", () => prepareObsidianRevision(sync));
        guardNode.append(sync);
        const reject = text('button', 'Preserve draft and reject', 'artifact-button');
        reject.type = 'button';
        reject.addEventListener('click', () => preserveAndRejectDraft(reject));
        guardNode.append(reject);
      } else {
        const pendingRepair = pendingReviewRepair(item);
        const repair = text('button', pendingRepair ? 'Preserve files and repair projection' : 'Preview preservation and repair', 'artifact-button');
        repair.disabled = state.reviewRepairBusy;
        repair.type = 'button';
        repair.addEventListener('click', () => repairObsidianProjection(repair));
        guardNode.append(repair);
      }
    }
    if (!payload) {
      $("companion-change-view").replaceChildren(text("p", "Loading the exact proposal…", "subtle"));
      return;
    }
    const preserveDraft = state.renderedCompanionCaseId === item.case_id
      && state.renderedCompanionRevision === item.case_revision;
    const draftDecisionId = preserveDraft ? state.companionDecision?.id : null;
    const draftFeedback = preserveDraft ? $("companion-feedback").value : "";
    renderCompanionMetadata(payload);
    $("companion-view-modes").querySelectorAll("button").forEach((button) => {
      button.classList.toggle("active", button.dataset.view === state.companionView);
    });
    renderCompanionChange(payload);
    renderCompanionDecisions(payload);
    $("companion-feedback").value = draftFeedback;
    if (draftDecisionId) {
      const option = (card.decision_options || []).find((candidate) => candidate.id === draftDecisionId);
      if (option) selectCompanionDecision(option);
    }
    const reviewPath = (payload.artifact_refs?.review || []).find((path) => String(path).startsWith("Review/"));
    const vaultName = state.snapshot?.product?.vault_name;
    const openNote = $("companion-open-note");
    openNote.hidden = !(reviewPath && vaultName);
    const paneType = state.snapshot?.product?.presentation?.obsidian_open_mode || "split";
    openNote.href = reviewPath && vaultName
      ? `obsidian://open?vault=${encodeURIComponent(vaultName)}&file=${encodeURIComponent(vaultNotePath(reviewPath))}&paneType=${encodeURIComponent(paneType)}`
      : "#";
    const repairPlan = pendingReviewRepair(item);
    $("companion-action-status").textContent = repairPlan
      ? repairPlanMessage(repairPlan)
      : guard.locked
        ? "The pending Obsidian edit owns this review until it is synced."
        : "";
    state.renderedCompanionCaseId = item.case_id;
    state.renderedCompanionRevision = item.case_revision;
  }

  function openCompanionInbox() {
    $("companion-inbox").hidden = false;
    $("companion-card").classList.add("inbox-open");
    $("companion-inbox-toggle").setAttribute("aria-expanded", "true");
    $("companion-inbox-close").focus();
  }

  function closeCompanionInbox(restoreFocus = true) {
    $("companion-inbox").hidden = true;
    $("companion-card").classList.remove("inbox-open");
    $("companion-inbox-toggle").setAttribute("aria-expanded", "false");
    if (restoreFocus) $("companion-inbox-toggle").focus();
  }

  function popoverSection(title, body) {
    const section = document.createElement("section");
    section.className = "popover-section";
    section.append(text("h3", title));
    section.append(body instanceof Node ? body : text("p", body));
    return section;
  }

  function knowledgeContextNode(display = {}) {
    const group = document.createElement("section");
    group.className = "why-review-context";
    group.append(
      popoverSection(
        "Topics",
        referenceList(
          display.topics,
          "No Topic hub was inside this run’s bounded candidate set; the Librarian will not invent one.",
          "topic"
        )
      ),
      popoverSection(
        "Tags",
        referenceList(
          (display.tags || []).map((tag) => `#${String(tag).replace(/^#/, "")}`),
          "No structural note tag was projected.",
          "tag"
        )
      ),
      popoverSection(
        "Related notes",
        referenceList(
          display.related_paths,
          "No existing Wiki note met this run’s bounded relevance threshold; the page can be connected in a later review."
        )
      )
    );
    return group;
  }

  function openCompanionPopover(kind, trigger = null) {
    const payload = state.companionDetail;
    if (!payload) return;
    const card = payload.case.review_card || {};
    const content = $("companion-popover-content");
    content.replaceChildren();
    const title = {
      context: "How this fits your knowledge system",
      why: "Why this needs your review",
      trust: "Why this decision is trustworthy",
      sources: "Sources used by this proposal",
      technical: "Technical record",
    }[kind] || "Review context";
    $("companion-popover-title").textContent = title;
    if (kind === "context") {
      const display = payload.display || {};
      content.append(
        knowledgeContextNode(display),
        popoverSection("Obsidian context", "Open the synchronized Review note in Obsidian to use its backlinks and local graph. The Rail does not recreate Obsidian’s graph.")
      );
    } else if (kind === "why") {
      const question = document.createElement("section");
      question.className = "why-review-question";
      const recommendation = card.recommendation || {};
      question.append(
        text("p", "Decision to make", "eyebrow"),
        text("h3", card.question || "Why does this need human review?"),
        text("strong", recommendation.headline || "The librarian found a source-grounded change worth considering", "recommendation-headline"),
        text("p", recommendation.detail || card.summary || "Review the exact proposal and its sources before deciding.")
      );
      const facts = document.createElement("div");
      facts.className = "why-review-facts";
      facts.append(
        popoverSection("Inbox position", $("companion-position").textContent),
        popoverSection("Approval applies to", `Exact revision ${payload.case.case_revision}`)
      );
      content.append(
        question,
        decisionFlowNode(card),
        knowledgeContextNode(payload.display || {}),
        ...(
          payload.display?.seed_health?.maturity === "seed"
            ? [popoverSection(
                "Seed health · transparent checklist",
                (() => {
                  const list = document.createElement("ul");
                  list.className = "seed-health-list";
                  (payload.display.seed_health.checks || []).forEach((check) => {
                    const item = document.createElement("li");
                    item.dataset.ok = String(Boolean(check.ok));
                    item.textContent = `${check.ok ? "✓" : "○"} ${check.label}`;
                    list.append(item);
                  });
                  return list;
                })()
              )]
            : []
        ),
        facts
      );
    } else if (kind === "trust") {
      content.append(
        popoverSection("Exact revision", `Your decision is bound to case revision ${payload.case.case_revision} and proposal ${payload.case.proposal_revision || "the current migration revision"}.`),
        popoverSection("Revalidation", "Before any write, the Librarian rechecks the source and target fingerprints. Changed evidence makes the old approval stale."),
        popoverSection("One canonical decision", "Rail, Obsidian, and the agent read and write the same case. A receipt records the outcome; optional Git adds rollback history.")
      );
    } else if (kind === "sources") {
      const sources = payload.proposal?.source_refs || [];
      const reportRefs = payload.artifact_refs?.report || [];
      if (reportRefs.length) {
        const reportContext = document.createElement("div");
        reportContext.append(
          text("p", "Generated synthesis for orientation; verified originals remain the factual evidence."),
          referenceList(reportRefs, "", "report", payload)
        );
        content.append(popoverSection("Research synthesis · context only", reportContext));
      }
      if (!sources.length) content.append(popoverSection("No source list", "The proposal did not expose source references in this projection."));
      sources.forEach((source) => content.append(popoverSection(referenceTitle(source), referenceList([source], "", "source"))));
    } else {
      content.append(
        popoverSection("Case", `${payload.case.case_id} · revision ${payload.case.case_revision} · ${humanize(payload.case.status)}`),
        popoverSection("Validation", payload.validation?.valid ? "The proposal contract passed its recorded deterministic checks." : "Validation is pending or requires attention."),
        popoverSection("Audit access", "Open the Dashboard to inspect raw checks, evidence objects, diffs, artifacts, memory eligibility, and audit JSON.")
      );
    }
    const popover = $("companion-popover");
    popover.dataset.kind = kind;
    const anchored = ["trust", "sources", "technical"].includes(kind) && trigger;
    popover.classList.toggle("compact-popover", Boolean(anchored));
    if (anchored) {
      const rect = trigger.getBoundingClientRect();
      const width = Math.min(460, window.innerWidth - 28);
      const left = Math.max(14, Math.min(rect.left, window.innerWidth - width - 14));
      popover.style.setProperty("--popover-left", `${left}px`);
      popover.style.setProperty("--popover-bottom", `${Math.max(14, window.innerHeight - rect.top + 8)}px`);
    }
    $("companion-popover-backdrop").hidden = false;
    popover.hidden = false;
    $("companion-popover-close").focus();
  }

  function closeCompanionPopover() {
    $("companion-popover-backdrop").hidden = true;
    $("companion-popover").hidden = true;
    $("companion-popover").classList.remove("compact-popover");
    delete $("companion-popover").dataset.kind;
  }

  function elapsedLabel(startedAt, finishedAt = null) {
    const started = Date.parse(startedAt || "");
    const finished = finishedAt ? Date.parse(finishedAt) : Date.now();
    if (!Number.isFinite(started) || !Number.isFinite(finished)) return "elapsed unknown";
    const seconds = Math.max(0, Math.floor((finished - started) / 1000));
    const minutes = Math.floor(seconds / 60);
    return minutes ? `${minutes}m ${seconds % 60}s` : `${seconds}s`;
  }

  function dashboardMetric(icon, value, label, detail, tone = "neutral") {
    const article = document.createElement("article");
    article.className = `dashboard-metric ${tone}`;
    article.append(
      text("span", icon, "dashboard-metric-icon"),
      text("strong", String(value), "dashboard-metric-value"),
      text("span", label, "dashboard-metric-label"),
      text("small", detail, "dashboard-metric-detail")
    );
    return article;
  }

  function dashboardHealthRow(label, detail, status = "neutral") {
    const row = document.createElement("div");
    row.className = `dashboard-health-row ${status}`;
    const copy = document.createElement("div");
    copy.append(text("strong", label), text("span", detail));
    row.append(text("span", status === "good" ? "✓" : status === "warning" ? "!" : "·", "health-symbol"), copy);
    return row;
  }

  function renderDashboardAnalytics() {
    const snapshot = state.snapshot;
    if (!snapshot) return;
    const metrics = $("dashboard-metrics");
    const health = $("dashboard-health");
    const activity = $("dashboard-activity");
    metrics.replaceChildren();
    health.replaceChildren();
    activity.replaceChildren();
    const active = (snapshot.cases || []).filter((item) => item.status !== "resolved");
    const stale = active.filter((item) => item.status === "stale").length;
    const failed = active.filter((item) => item.status === "failed").length;
    const deferred = active.filter((item) => item.status === "deferred").length;
    const recent = snapshot.runs?.recent || [];

    if (state.knowledgeSystem === "garden") {
      const collections = (snapshot.knowledge?.collections || []).filter(
        (item) => item.knowledge_system === "garden"
      );
      const indexed = collections.reduce(
        (total, item) => total + (item.indexed_notes || 0),
        0
      );
      const ready = collections.filter((item) => item.index_ready).length;
      const suggestions = (state.explore.garden?.opportunities || [])
        .filter((item) => item.knowledge_system === "garden").length;
      metrics.append(
        dashboardMetric("G", indexed, "Garden notes", `${collections.length} selected collection${collections.length === 1 ? "" : "s"}`, "human"),
        dashboardMetric("↔", Math.min(5, suggestions), "Suggestions", "Attention only · no model calls", suggestions ? "neutral" : "good"),
        dashboardMetric("○", active.length, "Durable decisions", `${deferred} deferred · ${stale} stale`, active.length ? "warning" : "good"),
        dashboardMetric("✓", snapshot.receipts?.count || 0, "Receipts", "Shared consequence history", "good")
      );
      $("dashboard-title").textContent = "Garden exploration health";
      $("dashboard-summary").textContent = `${indexed} human-owned note${indexed === 1 ? "" : "s"} indexed locally · ${Math.min(5, suggestions)} current suggestion${suggestions === 1 ? "" : "s"} · no autonomous writing.`;
      health.append(
        dashboardHealthRow("Selected collections", collections.length ? `${collections.length} bounded collection${collections.length === 1 ? " is" : "s are"} enabled.` : "No Garden collection is enabled.", collections.length ? "good" : "warning"),
        dashboardHealthRow("Local index", collections.length && ready === collections.length ? "Every enabled Garden collection has a current rebuildable segment." : `${ready} of ${collections.length} collection segments are current.`, collections.length && ready === collections.length ? "good" : "warning"),
        dashboardHealthRow("Human authorship", "Suggestions can open notes for comparison; they do not write synthesis or create Review cases.", "good"),
        dashboardHealthRow("Durable changes", failed || stale ? `${failed} failed · ${stale} stale decision${failed + stale === 1 ? "" : "s"} need attention.` : "Any requested AI-authored change still uses the canonical decision and receipt lifecycle.", failed || stale ? "warning" : "good")
      );
    } else if (state.knowledgeSystem === "molecular_zettelkasten") {
      const workbench = snapshot.practice?.molecular_workbench || {};
      const counts = workbench.counts || {};
      const relationships = workbench.relationship_stats || {};
      const total = counts.Total || 0;
      metrics.append(
        dashboardMetric("A", counts.Atom || 0, "Atoms", "Distilled ideas", "human"),
        dashboardMetric("M", counts.Molecule || 0, "Molecules", "Connected ideas", "mixed"),
        dashboardMetric("◆", counts.Alloy || 0, "Alloys", "Original expressions", "gold"),
        dashboardMetric("↔", relationships.resolved || 0, "Connections", `${relationships.cross_system || 0} cross-system`, "good"),
        dashboardMetric("○", active.length, "Candidates", `${deferred} deferred`, active.length ? "warning" : "good"),
        dashboardMetric("Σ", total, "Workbench notes", `${counts.Untyped || 0} not yet typed`, counts.Untyped ? "warning" : "human")
      );
      $("dashboard-title").textContent = "Molecular Workbench health";
      $("dashboard-summary").textContent = `${total} human-owned knowledge note${total === 1 ? "" : "s"} · ${relationships.resolved || 0} resolved reference${relationships.resolved === 1 ? "" : "s"} · ${active.length} managed decision${active.length === 1 ? "" : "s"} waiting.`;
      health.append(
        dashboardHealthRow("Shared index", "Counts and references come from the same local relationship view used by Garden and search.", "good"),
        dashboardHealthRow("Human authorship", "The guide can select material and ask one question; it does not write the synthesis.", "good"),
        dashboardHealthRow("Cross-system context", `${relationships.cross_system || 0} resolved reference${relationships.cross_system === 1 ? "" : "s"} currently bridge the Workbench with another system.`, "good"),
        dashboardHealthRow("Promotion queue", failed || stale ? `${failed} failed · ${stale} stale candidate${failed + stale === 1 ? "" : "s"}.` : `${active.length} candidate${active.length === 1 ? "" : "s"} remain under the canonical review lifecycle.`, failed || stale ? "warning" : "good")
      );
    } else {
      const source = snapshot.analytics?.sources || {};
      const wiki = snapshot.analytics?.wiki || {};
      const efficiency = snapshot.analytics?.efficiency || {};
      metrics.append(
        dashboardMetric("R", source.total || 0, "Raw sources", `${source.tracked || 0} tracked in the manifest`, "bronze"),
        dashboardMetric("◉", `${source.coverage_percent ?? 0}%`, "Source coverage", `${source.covered_current || 0} current · ${source.untracked || 0} untracked`, source.coverage_percent === 100 ? "good" : "warning"),
        dashboardMetric("W", wiki.total || 0, "Wiki pages", `${wiki.cataloged || 0} cataloged`, "gold"),
        dashboardMetric("↗", `${wiki.traceability_percent ?? 0}%`, "Traceable", `${wiki.source_links || 0} source links`, wiki.traceability_percent === 100 ? "good" : "warning"),
        dashboardMetric("○", active.length, "Open reviews", `${deferred} deferred · ${stale} stale`, active.length ? "warning" : "good"),
        dashboardMetric("✓", snapshot.receipts?.count || 0, "Receipts", "Durable operation records", "good")
      );
      $("dashboard-title").textContent = "Wiki knowledge health";
      $("dashboard-summary").textContent = `${source.total || 0} Raw source${source.total === 1 ? "" : "s"} · ${wiki.total || 0} Wiki page${wiki.total === 1 ? "" : "s"} · ${active.length} review decision${active.length === 1 ? "" : "s"} waiting.`;
      health.append(
        dashboardHealthRow("Source manifest", !source.manifest_available ? "The manifest is not built yet." : source.manifest_errors ? `${source.manifest_errors} malformed manifest record${source.manifest_errors === 1 ? "" : "s"}.` : source.untracked ? `${source.untracked} Raw source${source.untracked === 1 ? " is" : "s are"} not tracked yet.` : "Every current Raw source is tracked.", source.manifest_available && !source.manifest_errors && !source.untracked ? "good" : "warning"),
        dashboardHealthRow("Wiki catalog", !wiki.catalog_available ? "The catalog is not built yet." : wiki.catalog_errors ? `${wiki.catalog_errors} malformed catalog record${wiki.catalog_errors === 1 ? "" : "s"}.` : wiki.uncataloged ? `${wiki.uncataloged} Wiki page${wiki.uncataloged === 1 ? " is" : "s are"} not cataloged yet.` : "Every Wiki page is represented in the catalog.", wiki.catalog_available && !wiki.catalog_errors && !wiki.uncataloged ? "good" : "warning"),
        dashboardHealthRow("Review lifecycle", failed || stale ? `${failed} failed · ${stale} stale case${failed + stale === 1 ? "" : "s"} need attention.` : `${active.length} active case${active.length === 1 ? "" : "s"}; no stale or failed work.`, failed || stale ? "warning" : "good"),
        dashboardHealthRow("Git checkpoints", snapshot.product?.git_enabled ? (recent.some((run) => run.git_status && run.git_status !== "unavailable") ? "Enabled; recent receipt history includes Git status." : "Enabled; no successful checkpoint has been recorded yet.") : "Optional Git checkpoints are disabled.", snapshot.product?.git_enabled ? "good" : "neutral"),
        dashboardHealthRow("Model efficiency", efficiency.reported_receipts ? `${efficiency.model_calls || 0} reported model call${efficiency.model_calls === 1 ? "" : "s"} · ${(efficiency.total_tokens || 0).toLocaleString()} tokens across ${efficiency.reported_receipts} receipt${efficiency.reported_receipts === 1 ? "" : "s"}.` : "No token usage has been reported by the current agent host yet; deterministic work remains recorded in receipts.", efficiency.reported_receipts ? "good" : "neutral")
      );
    }

    const readiness = snapshot.memory?.readiness || {};
    const memoryGood = ["available", "ready", "healthy", "off"].includes(readiness.status);
    health.append(
      dashboardHealthRow("Optional memory", readiness.message || "No provider status is available.", memoryGood ? "good" : "warning"),
      dashboardHealthRow("Automation", snapshot.product?.automation_preference === "manual" ? "Manual runs only; nothing runs unattended." : `${humanize(snapshot.product?.automation_preference)} schedule uses the same review and validation policy.`, "neutral")
    );

    if (!recent.length) {
      activity.append(text("p", "No completed librarian runs yet.", "subtle"));
    } else {
      recent.slice(0, 5).forEach((run) => {
        const row = document.createElement("div");
        row.className = "dashboard-activity-row";
        const copy = document.createElement("div");
        copy.append(
          text("strong", friendlyRunGoal(run)),
          text("span", `${humanize(run.verdict)} · ${elapsedLabel(run.started_at, run.finished_at)} · ${run.receipt_id}`)
        );
        row.append(text("span", run.verdict === "applied" ? "✓" : "○", "activity-symbol"), copy);
        activity.append(row);
      });
    }
  }

  function opportunityLens(item) {
    if (["possible_connection", "possible_bridge"].includes(item.kind)) return "connect";
    if (item.kind === "possible_tension") return "question";
    if (["unconnected_note", "molecular_composition"].includes(item.kind)) return "develop";
    return "connect";
  }

  function opportunityLabel(item) {
    return {
      possible_connection: "Possible connection",
      possible_bridge: "Possible bridge",
      possible_tension: "Possible tension",
      unconnected_note: "Unconnected note",
      molecular_composition: "Possible composition"
    }[item.kind] || humanize(item.kind || "opportunity");
  }

  function opportunitySupport(item) {
    const supplied = item.support || {};
    const signalKinds = (item.signals || []).map((signal) => signal.kind).filter(Boolean);
    const level = supplied.level || item.support_tier || (signalKinds.length >= 3 ? "strong" : signalKinds.length >= 2 ? "moderate" : "limited");
    const reasons = Array.isArray(supplied.reasons) ? supplied.reasons : [
      ...signalKinds.map(humanize)
    ];
    const label = {
      strong: "Strong signals",
      moderate: "Worth comparing",
      limited: "Exploratory",
      useful: "Worth comparing",
      light: "Exploratory"
    }[level] || "Exploratory";
    return { level, label, reasons: [...new Set(reasons)].slice(0, 4) };
  }

  function opportunityShape(item) {
    if (item.knowledge_system === "garden") return "garden";
    const available = new Set(
      (state.snapshot?.practice?.molecular_workbench?.creation_capabilities || [])
        .flatMap((capability) => capability.shapes || [])
    );
    if (item.kind === "molecular_composition" && available.has("molecule")) {
      return "molecule";
    }
    return state.snapshot?.practice?.molecular_workbench?.primary_action?.shape
      || (available.has("atom") ? "atom" : [...available][0] || null);
  }

  function shapeActionLabel(shape) {
    return {
      garden: "Plant in Garden",
      atom: "Distill to Atom",
      molecule: "Relate as Molecule",
      alloy: "Develop as Alloy"
    }[shape] || "Start in Obsidian";
  }

  function opportunityCard(item) {
    const card = document.createElement("article");
    card.className = `opportunity-card opportunity-${opportunityLens(item)}`;
    const heading = document.createElement("div");
    heading.className = "opportunity-card-heading";
    heading.append(
      text("span", opportunityLabel(item), "opportunity-kind"),
      text("span", opportunitySupport(item).label, "opportunity-basis")
    );
    const title = text("h3", (item.subjects || []).map((subject) => subject.title || referenceTitle(subject.path)).join(" ↔ ") || "Linked notes");
    const subjects = document.createElement("div");
    subjects.className = "opportunity-subjects";
    (item.subjects || []).forEach((subject) => {
      const link = document.createElement("a");
      link.className = "artifact-button";
      link.href = obsidianHref(subject.path);
      link.textContent = `Open: ${subject.title || referenceTitle(subject.path)}`;
      link.title = subject.path;
      subjects.append(link);
    });
    const signals = [...new Set(
      (item.signals || []).flatMap((signal) => signal.values || []).map(humanize)
    )].slice(0, 6);
    const support = opportunitySupport(item);
    const chips = document.createElement("div");
    chips.className = "opportunity-chips";
    support.reasons.forEach((reason) => chips.append(text("span", reason, "opportunity-chip")));
    const evidence = document.createElement("details");
    evidence.className = "opportunity-evidence";
    evidence.append(
      text("summary", "Why this surfaced"),
      chips,
      text(
        "p",
        signals.length
          ? signals.join(", ")
          : "No explicit connections yet.",
        "subtle"
      )
    );
    const handoff = document.createElement("div");
    handoff.className = "opportunity-handoff";
    const shape = opportunityShape(item);
    const start = text("button", shapeActionLabel(shape), "artifact-button");
    start.type = "button";
    start.disabled = !shape || !handoffDestination(shape);
    const handoffStatus = text(
      "p",
      start.disabled
        ? "Confirm a compatible human-owned creation folder in Settings to use this handoff."
        : "Opens a minimal scaffold; your prose remains yours.",
      "subtle"
    );
    start.addEventListener("click", () => startCreationHandoff({
      shape,
      subjects: item.subjects || [],
      opportunity: item,
      guidingQuestion: state.snapshot?.practice?.molecular_workbench?.guiding_question || null,
      trigger: start,
      status: handoffStatus
    }));
    handoff.append(start, handoffStatus);
    card.append(
      heading,
      title,
      subjects,
      text("p", item.guidance || "Compare these notes and decide whether the connection is useful."),
      evidence,
      handoff
    );
    return card;
  }

  function setObsidianAction(element, path, label) {
    const available = Boolean(path && state.snapshot?.product?.vault_name);
    element.hidden = !available;
    element.href = available ? obsidianHref(path) : "#";
    if (label) element.textContent = label;
  }

  function renderGardenPractice() {
    const practice = state.snapshot?.practice?.garden;
    if (!practice) return;
    const home = practice.home || {};
    const homeNote = home.status === "ready" ? home.note : home.suggestion;
    const homeTitle = homeNote?.title || referenceTitle(homeNote?.path || "Garden Home");
    const title = $("garden-home-title");
    const status = $("garden-home-status");
    if (!practice.enabled) {
      title.textContent = "Garden is off";
      status.textContent = "Enable a human-owned Garden collection in Settings when you want this practice.";
    } else if (home.status === "ready") {
      title.textContent = homeTitle;
      status.textContent = "Your chosen entrance. Return here whenever the garden begins to feel scattered.";
    } else if (home.suggestion) {
      title.textContent = `Possible Home · ${homeTitle}`;
      status.textContent = "This looks like a useful entrance. Confirm it as Garden Home in Settings when it feels right.";
    } else if (home.status === "unavailable") {
      title.textContent = "Garden Home is unavailable";
      status.textContent = "The configured Home cannot be opened under the current collection and privacy boundaries.";
    } else {
      title.textContent = "Choose your Garden Home";
      status.textContent = "Create or choose one note that can remain the entrance to every path.";
    }
    setObsidianAction(
      $("garden-home-open"),
      homeNote?.path,
      home.status === "ready" ? "Open Home in Obsidian" : "Open possible Home"
    );

    const next = practice.next_context || {};
    $("garden-next-label").textContent = next.label || "Choose one next move";
    $("garden-next-note").textContent = next.note?.title
      || referenceTitle(next.note?.path || "Start with one note");
    setObsidianAction(
      $("garden-continue"),
      practice.primary_action?.path,
      practice.primary_action?.label || "Continue in Obsidian"
    );

    const counts = practice.topology?.counts || {};
    const stateBox = $("garden-state");
    stateBox.replaceChildren();
    if (!practice.enabled) {
      stateBox.append(text("p", "No Garden collection is enabled.", "subtle"));
      return;
    }
    const metrics = document.createElement("div");
    metrics.className = "practice-state-metrics";
    [
      ["Rooted", counts.rooted || 0],
      ["Unplaced", counts.unplaced || 0],
      ["Dead ends", counts.dead_ends || 0],
      ["Beyond Garden", counts.external_references || 0]
    ].forEach(([label, value]) => {
      const metric = document.createElement("span");
      metric.append(text("strong", String(value)), text("small", label));
      metrics.append(metric);
    });
    stateBox.append(
      metrics,
      text(
        "p",
        `${counts.notes || 0} note${counts.notes === 1 ? "" : "s"} in this Garden. These are navigation cues, not quality scores.`,
        "subtle"
      )
    );
  }

  function renderWorkbenchPractice() {
    const practice = state.snapshot?.practice?.molecular_workbench;
    if (!practice) return;
    const materials = $("workbench-materials");
    materials.replaceChildren();
    (practice.selected_material || []).forEach((item) => {
      const link = document.createElement("a");
      link.href = obsidianHref(item.path);
      link.className = "workbench-material";
      link.append(
        text("strong", item.title || referenceTitle(item.path)),
        text("span", item.type || "Note")
      );
      materials.append(link);
    });
    if (!materials.children.length) {
      materials.append(text("p", "Add or select one note to begin.", "subtle"));
    }
    $("workbench-question").textContent = practice.guiding_question
      || "What is the smallest idea here that you can state in your own words?";
    const action = $("workbench-create");
    action.textContent = practice.primary_action?.label || "Choose a creation destination";
    action.disabled = !practice.primary_action?.enabled;
    action.dataset.shape = practice.primary_action?.shape || "";
    if (!practice.primary_action?.enabled) {
      $("workbench-handoff-status").textContent = practice.selected_material?.length
        ? "You can explore this material now. Confirm a compatible creation destination in Settings when you want to write."
        : "Your own words begin with a small selection.";
    } else if (!$("workbench-handoff-status").dataset.active) {
      $("workbench-handoff-status").textContent = "Creates a minimal starting scaffold; it does not write your insight.";
    }
  }

  function startWorkbenchHandoff() {
    const practice = state.snapshot?.practice?.molecular_workbench;
    const shape = practice?.primary_action?.shape;
    const status = $("workbench-handoff-status");
    status.dataset.active = "true";
    return startCreationHandoff({
      shape,
      subjects: practice?.selected_material || [],
      opportunity: practice?.context_opportunity || null,
      guidingQuestion: practice?.guiding_question || null,
      trigger: $("workbench-create"),
      status
    });
  }

  function renderExplore(system) {
    const key = system === "molecular" ? "molecular" : "garden";
    const list = $(`${key}-opportunities`);
    const status = $(`${key}-explore-status`);
    if (!list || !status) return;
    const payload = state.explore[key];
    if (state.exploreLoading[key]) {
      status.textContent = "Checking current revision-bound suggestions…";
      return;
    }
    const focus = state.exploreFocus[key];
    const eligible = (payload?.opportunities || [])
      .filter((item) => item.knowledge_system === system)
      .filter((item) => opportunityLens(item) === focus);
    const visible = Math.min(state.exploreVisible[key], eligible.length);
    const opportunities = eligible.slice(0, visible);
    document.querySelectorAll(`[data-explore-system="${key}"]`).forEach((button) => {
      const active = button.dataset.exploreFocus === focus;
      button.classList.toggle("active", active);
      button.setAttribute("aria-pressed", String(active));
    });
    list.replaceChildren(...opportunities.map(opportunityCard));
    const more = $(`${key}-explore-more`);
    const cachedRemaining = Math.max(0, eligible.length - visible);
    const serverRemaining = payload?.next_offset != null;
    more.hidden = cachedRemaining === 0 && !serverRemaining;
    more.textContent = cachedRemaining
      ? `Show ${Math.min(5, cachedRemaining)} more suggestion${cachedRemaining === 1 ? "" : "s"}`
      : "Load more current suggestions";
    if (opportunities.length) {
      status.textContent = `Showing ${visible} ${focus} idea${visible === 1 ? "" : "s"} for your attention.`;
    } else {
      const collections = (state.snapshot?.knowledge?.collections || []).filter(
        (item) => item.knowledge_system === system
      );
      status.textContent = collections.some((item) => item.index_ready)
        ? "No current high-signal suggestions. Leaving notes unconnected can be the right choice."
        : "The local index is not ready yet. Run a Librarian preflight or Explore refresh, then reload.";
    }
  }

  async function loadExplore(system, append = false) {
    const key = system === "molecular" ? "molecular" : "garden";
    const current = state.explore[key];
    const offset = append ? current?.next_offset : 0;
    if (append && offset == null) return;
    state.exploreLoading[key] = true;
    renderExplore(system);
    try {
      const page = await api(`/api/explore?system=${encodeURIComponent(key)}&limit=100&offset=${offset || 0}`);
      if (append && current) {
        const known = new Set((current.opportunities || []).map((item) => item.opportunity_id));
        page.opportunities = [
          ...(current.opportunities || []),
          ...(page.opportunities || []).filter((item) => !known.has(item.opportunity_id))
        ];
      }
      state.explore[key] = page;
      state.exploreVisible[key] = append ? state.exploreVisible[key] + 5 : 5;
    } catch (error) {
      state.explore[key] = { opportunities: [], error: error.message };
      const status = $(`${key}-explore-status`);
      if (status) status.textContent = error.message;
    } finally {
      state.exploreLoading[key] = false;
      renderExplore(system);
    }
  }

  async function showMoreExplore(system) {
    const key = system === "molecular" ? "molecular" : "garden";
    const focus = state.exploreFocus[key];
    const cached = (state.explore[key]?.opportunities || [])
      .filter((item) => item.knowledge_system === system)
      .filter((item) => opportunityLens(item) === focus);
    if (state.exploreVisible[key] < cached.length) {
      state.exploreVisible[key] += 5;
      renderExplore(system);
      return;
    }
    await loadExplore(system, true);
  }

  async function checkNoteAccess() {
    const path = $("access-check-path").value.trim();
    const result = $("access-check-result");
    if (!path) {
      result.textContent = "Enter one vault-relative note path.";
      return;
    }
    result.textContent = "Checking the current policy…";
    try {
      const payload = await api(`/api/access?path=${encodeURIComponent(path)}`);
      result.replaceChildren();
      const labels = {
        local_read: "Read locally",
        model: "Use in model context",
        advice: "Suggest connections",
        propose: "Prepare a proposal",
        apply: "Apply a requested, approved change"
      };
      const reasonLabels = {
        ACCESS_ALLOWED: "Allowed",
        ACCESS_NO_READ: "Blocked by a no-read folder",
        ACCESS_NO_MODEL: "Local only",
        ACCESS_NO_WRITE: "AI changes blocked",
        ACCESS_HUMAN_REQUEST_REQUIRED: "Explicit request required",
        ACCESS_EXACT_APPROVAL_REQUIRED: "Exact approval required",
        ACCESS_UNREGISTERED: "Outside enabled collections",
        ACCESS_SYSTEM_DISABLED: "System is off",
        ACCESS_AMBIGUOUS_COLLECTION: "Boundary choice required",
        ACCESS_PROTECTED_FIELD: "Protected policy field"
      };
      Object.entries(labels).forEach(([intent, label]) => {
        const decision = payload.decisions?.[intent] || {};
        const row = document.createElement("div");
        row.append(
          text("strong", label),
          text(
            "span",
            decision.allow
              ? "Allowed"
              : reasonLabels[(decision.reason_codes || [])[0]] || humanize((decision.reason_codes || ["Denied"])[0]),
            decision.allow ? "access-allowed" : "access-denied"
          )
        );
        result.append(row);
      });
      result.append(text("p", payload.guarantee_scope || "", "subtle"));
    } catch (error) {
      result.textContent = error.message;
    }
  }

  function activeJourney() {
    return (state.snapshot?.journeys?.journeys || []).find(
      (item) => item.journey === state.knowledgeSystem
    ) || null;
  }

  function renderCalmNudges() {
    const attribution = state.snapshot?.revision_attribution;
    const pending = attribution?.available === false
      ? []
      : (attribution?.pending || []);
    const currentAttribution = pending[0] || null;
    const attributionCard = $("revision-attribution");
    attributionCard.hidden = !currentAttribution;
    if (currentAttribution) {
      $("revision-attribution-path").textContent = referenceTitle(currentAttribution.path);
      $("revision-attribution-more").textContent = [
        currentAttribution.path,
        pending.length > 1
          ? `${pending.length - 1} more changed note${pending.length === 2 ? "" : "s"}`
          : null
      ].filter(Boolean).join(" · ");
    }

    const journey = activeJourney();
    const guide = $("journey-guide");
    guide.hidden = Boolean(currentAttribution) || !journey?.visible;
    const restart = $("settings-restart-journey");
    const resume = $("settings-resume-journey");
    restart.disabled = !journey;
    restart.textContent = journey
      ? `Restart ${journey.label} guide`
      : "Restart first-run guide";
    resume.hidden = !journey?.dismissed;
    resume.textContent = journey
      ? `Resume ${journey.label} guide`
      : "Resume first-run guide";
    if (guide.hidden) return;
    $("journey-guide-eyebrow").textContent = `${journey.label.toUpperCase()} · FIRST STEPS`;
    if (!journey.started) {
      $("journey-guide-title").textContent = `Learn ${journey.label} one move at a time`;
      $("journey-guide-body").textContent = journey.invitation;
      $("journey-guide-progress").textContent = `${journey.step_count} brief steps · Optional`;
      $("journey-guide-dismiss").textContent = "Hide guide";
      $("journey-guide-next").textContent = "Show me how";
    } else {
      $("journey-guide-title").textContent = journey.current_step.title;
      $("journey-guide-body").textContent = journey.current_step.body;
      $("journey-guide-progress").textContent = `Step ${journey.step_number} of ${journey.step_count}`;
      $("journey-guide-dismiss").textContent = "Pause guide";
      $("journey-guide-next").textContent = journey.step_number === journey.step_count
        ? "Finish"
        : "Next";
    }
  }

  async function updateJourney(action) {
    const journey = activeJourney();
    if (!journey) return;
    const buttons = [$("journey-guide-next"), $("journey-guide-dismiss"), $("settings-resume-journey"), $("settings-restart-journey")];
    buttons.forEach((button) => { button.disabled = true; });
    $("journey-guide-status").textContent = "Saving your place…";
    $("settings-journey-status").textContent = "Saving your place…";
    try {
      state.snapshot.journeys = await api("/api/journeys", {
        method: "POST",
        body: JSON.stringify({ journey: journey.journey, action })
      });
      $("journey-guide-status").textContent = "";
      $("settings-journey-status").textContent = action === "restart"
        ? "The guide will begin again in this practice."
        : "";
      renderCalmNudges();
    } catch (error) {
      $("journey-guide-status").textContent = error.message;
      $("settings-journey-status").textContent = error.message;
    } finally {
      buttons.forEach((button) => { button.disabled = false; });
    }
  }

  async function confirmRevisionAttribution(actor) {
    const pending = state.snapshot?.revision_attribution?.pending || [];
    const current = pending[0];
    if (!current) return;
    const buttons = Array.from(document.querySelectorAll("[data-revision-actor]"));
    buttons.forEach((button) => { button.disabled = true; });
    $("revision-attribution-status").textContent = "Recording your confirmation…";
    try {
      state.snapshot.revision_attribution = await api("/api/revisions/attribute", {
        method: "POST",
        body: JSON.stringify({
          observation_id: current.observation_id,
          actor,
          idempotency_key: `rail_revision_attribution_${crypto.randomUUID()}`
        })
      });
      $("revision-attribution-status").textContent = "";
      renderCalmNudges();
    } catch (error) {
      $("revision-attribution-status").textContent = error.message;
    } finally {
      buttons.forEach((button) => { button.disabled = false; });
    }
  }

  function availableKnowledgeDomains(snapshot = state.snapshot) {
    const declared = new Set(
      (snapshot?.knowledge?.systems || [])
        .map((item) => item.knowledge_system)
        .filter(Boolean)
    );
    if (!declared.size) {
      // Compatibility for old snapshots and upgrade fixtures that predate the
      // shared knowledge-system projection.
      declared.add("wiki");
      if (snapshot?.molecular?.enabled) declared.add("molecular");
    }
    return ["wiki", "garden", "molecular_zettelkasten"].filter((domain) =>
      declared.has(domain === "molecular_zettelkasten" ? "molecular" : domain)
    );
  }

  function normalizeKnowledgeDomain() {
    const available = availableKnowledgeDomains();
    if (!available.includes(state.knowledgeSystem)) {
      state.knowledgeSystem = available[0] || "wiki";
    }
    return available;
  }

  function renderLayers() {
    const snapshot = state.snapshot;
    const availableDomains = normalizeKnowledgeDomain();
    document.body.dataset.knowledgeSystem = state.knowledgeSystem;
    const decisionCases = snapshot.cases || [];
    const activeDecisionCases = decisionCases.filter(isActionableCase);
    document.body.dataset.hasDecisions = String(activeDecisionCases.length > 0);
    const statuses = {};
    decisionCases.forEach((item) => {
      statuses[item.status] = (statuses[item.status] || 0) + 1;
    });
    const ages = activeDecisionCases
      .map((item) => item.age_days)
      .filter((value) => Number.isFinite(value));
    $("raw-count").textContent = snapshot.layers.raw.count;
    $("review-count").textContent = activeDecisionCases.length;
    $("wiki-count").textContent = snapshot.layers.wiki.count;
    const operatingMode = ["review_first", "review-first"].includes(snapshot.product.mode)
      ? "Review-first"
      : humanize(snapshot.product.mode);
    $("mode-line").textContent = `${operatingMode} · Receipt-backed`;
    $("receipt-count").textContent = `${snapshot.receipts.count} receipt${snapshot.receipts.count === 1 ? "" : "s"}`;
    $("waiting-count").textContent = statuses.awaiting_review || 0;
    $("deferred-count").textContent = statuses.deferred || 0;
    $("stale-count").textContent = statuses.stale || 0;
    const oldest = ages.length ? Math.max(...ages) : null;
    $("oldest-age").textContent = oldest == null ? "—" : `${oldest}d`;
    $("backlog-warning").hidden = activeDecisionCases.length < snapshot.review.backlog_limit;
    // Companion mode presents every unresolved review as one shared inbox,
    // including deferred items that remain available across all surfaces.
    $("compact-review-count").textContent = activeDecisionCases.length;
    $("compact-review-context").textContent = oldest == null
      ? "Open the durable inbox"
      : `Oldest waiting case: ${oldest}d`;
    $("product-tabs").hidden = availableDomains.length <= 1;
    $("wiki-tab").hidden = !availableDomains.includes("wiki");
    $("garden-tab").hidden = !availableDomains.includes("garden");
    $("molecular-tab").hidden = !availableDomains.includes("molecular_zettelkasten");
    document.querySelectorAll(".product-tab").forEach((button) => {
      const active = button.dataset.domain === state.knowledgeSystem;
      button.classList.toggle("active", active);
      button.setAttribute("aria-pressed", String(active));
    });
    renderCalmNudges();
    $("wiki-overview").hidden = state.knowledgeSystem !== "wiki";
    $("garden-overview").hidden = state.knowledgeSystem !== "garden";
    $("molecular-overview").hidden = state.knowledgeSystem !== "molecular_zettelkasten";
    $("review-dimensions").hidden = state.knowledgeSystem !== "wiki";
    $("filters").hidden = false;
    $("molecular-case-filters").hidden = true;
    $("queue-eyebrow").textContent = "GLOBAL DECISIONS";
    $("queue-title").textContent = "Decision queue";
    const active = snapshot.runs.active[0];
    if (active) {
      $("run-state").textContent = active.state.replaceAll("_", " ");
      $("run-detail").textContent = `${active.goal} · ${elapsedLabel(active.started_at)} · safe point ${active.safe_resume_point || "starting"}`;
      $("run-strip").classList.add("active");
      $("memory-state").textContent = "Memory pending";
    } else {
      const recent = snapshot.runs.recent[0];
      $("run-state").textContent = recent ? `Last run: ${recent.verdict}` : "Up to date";
      $("run-detail").textContent = recent ? friendlyRunGoal(recent) : "No active librarian run";
      const readiness = snapshot.memory?.readiness;
      const memoryStatus = snapshot.memory?.latest_status
        || readiness?.status
        || recent?.memory_status
        || "off";
      $("memory-state").textContent = snapshot.memory?.latest_status
        ? `Memory ${humanize(memoryStatus)}`
        : readiness?.provider
          ? `${readiness.provider} ${humanize(memoryStatus)}`
          : `Memory ${humanize(memoryStatus)}`;
      $("memory-state").dataset.status = memoryStatus;
    }
    const readiness = snapshot.memory?.readiness;
    if (readiness) {
      $("provider-summary").textContent = readiness.provider
        ? `${readiness.provider} · ${humanize(readiness.status)} · ${readiness.message}`
        : readiness.message;
    }
    if (state.knowledgeSystem === "garden") {
      renderGardenPractice();
      if ($("garden-advisor").open) renderExplore("garden");
    }
    if (state.knowledgeSystem === "molecular_zettelkasten") {
      renderWorkbenchPractice();
      if ($("molecular-advisor").open) renderExplore("molecular");
      renderMolecular();
    }
    renderDashboardAnalytics();
    renderCompanion();
  }

  async function switchKnowledgeSystem(domain) {
    if (!availableKnowledgeDomains().includes(domain)) return;
    state.knowledgeSystem = domain;
    renderLayers();
    renderCases();
  }

  function filteredMolecularNodes() {
    const nodes = state.snapshot?.molecular?.graph?.nodes || [];
    return nodes.filter((node) =>
      (state.molecularOrigin === "all" || node.origin === state.molecularOrigin)
      && (state.molecularType === "all" || node.type === state.molecularType)
    );
  }

  function selectMolecularNode(nodeId) {
    state.molecularNode = nodeId;
    renderMolecular();
  }

  async function loadMolecularMap() {
    if (
      state.molecularGraphLoading
      || state.snapshot?.molecular?.graph
      || !state.snapshot?.molecular?.enabled
    ) return;
    state.molecularGraphLoading = true;
    renderMolecular();
    try {
      const payload = await api("/api/molecular-map");
      state.snapshot.molecular = {
        ...(state.snapshot.molecular || {}),
        ...payload,
      };
    } catch (error) {
      state.snapshot.molecular = {
        ...(state.snapshot.molecular || {}),
        map_error: error.message,
      };
    } finally {
      state.molecularGraphLoading = false;
      renderMolecular();
      renderDashboardAnalytics();
    }
  }

  function renderMolecular() {
    const graph = state.snapshot?.molecular?.graph;
    const practiceCounts = state.snapshot?.practice?.molecular_workbench?.counts || {};
    $("molecular-overview").dataset.graphReady = String(Boolean(graph));
    if (!graph) {
      $("atom-count").textContent = practiceCounts.Atom || 0;
      $("molecule-count").textContent = practiceCounts.Molecule || 0;
      $("alloy-count").textContent = practiceCounts.Alloy || 0;
      $("orphan-count").textContent = "0";
      $("molecular-map").replaceChildren();
      $("map-empty").hidden = false;
      $("map-empty").textContent = state.molecularGraphLoading
        ? "Building a bounded map from the local Knowledge Index…"
        : state.snapshot?.molecular?.map_error
          ? state.snapshot.molecular.map_error
          : "Open this detail to derive a bounded map from the shared local index.";
      $("map-detail-title").textContent = "Connector advice is ready";
      $("map-detail-statement").textContent = "The local segmented index can suggest notes to compare without writing your synthesis.";
      $("map-detail-facts").replaceChildren();
      $("map-detail-links").replaceChildren();
      $("map-open-note").hidden = true;
      $("molecular-node-list").replaceChildren(
        text("p", "No explicit Molecular graph is available yet.", "subtle")
      );
      return;
    }
    const counts = graph.counts || {};
    $("atom-count").textContent = counts.atoms || 0;
    $("molecule-count").textContent = counts.molecules || 0;
    $("alloy-count").textContent = counts.alloys || 0;
    $("orphan-count").textContent = counts.orphans || 0;
    if (!$("molecular-map-disclosure").open) return;
    const filtered = filteredMolecularNodes();
    if (state.molecularNode && !filtered.some((node) => node.id === state.molecularNode)) {
      state.molecularNode = null;
    }
    const edgeNodes = new Set();
    if (state.molecularNode) {
      edgeNodes.add(state.molecularNode);
      for (let hop = 0; hop < 2; hop += 1) {
        const current = new Set(edgeNodes);
        (graph.edges || []).forEach((edge) => {
          if (current.has(edge.source)) edgeNodes.add(edge.target);
          if (current.has(edge.target)) edgeNodes.add(edge.source);
        });
      }
    }
    const visible = (
      state.molecularNode
        ? filtered.filter((node) => edgeNodes.has(node.id))
        : filtered.slice(0, 15)
    );
    const visibleIds = new Set(visible.map((node) => node.id));
    const visibleEdges = (graph.edges || []).filter(
      (edge) => visibleIds.has(edge.source) && visibleIds.has(edge.target)
    );
    const columns = { Atom: 130, Molecule: 380, Alloy: 630 };
    const grouped = { Atom: [], Molecule: [], Alloy: [] };
    visible.forEach((node) => (grouped[node.type] || grouped.Atom).push(node));
    const positions = new Map();
    Object.entries(grouped).forEach(([type, nodes]) => {
      const spacing = Math.min(82, 280 / Math.max(1, nodes.length));
      const start = 40 + Math.max(0, (280 - spacing * Math.max(0, nodes.length - 1)) / 2);
      nodes.forEach((node, index) => positions.set(node.id, {
        x: columns[type],
        y: start + index * spacing
      }));
    });
    const svg = $("molecular-map");
    svg.replaceChildren();
    const ns = "http://www.w3.org/2000/svg";
    visibleEdges.forEach((edge) => {
      const source = positions.get(edge.source);
      const target = positions.get(edge.target);
      if (!source || !target) return;
      const line = document.createElementNS(ns, "line");
      line.setAttribute("x1", source.x);
      line.setAttribute("y1", source.y);
      line.setAttribute("x2", target.x);
      line.setAttribute("y2", target.y);
      line.setAttribute("class", `map-edge ${edge.kind || "related"}`);
      svg.append(line);
    });
    visible.forEach((node) => {
      const position = positions.get(node.id);
      const group = document.createElementNS(ns, "g");
      group.setAttribute("class", `map-node ${node.type.toLowerCase()}${state.molecularNode === node.id ? " selected" : ""}`);
      group.setAttribute("transform", `translate(${position.x} ${position.y})`);
      group.setAttribute("tabindex", "0");
      group.setAttribute("role", "button");
      group.setAttribute("aria-label", `${node.type}: ${node.title}; origin ${node.origin}`);
      const shape = document.createElementNS(ns, node.type === "Atom" ? "circle" : node.type === "Alloy" ? "polygon" : "rect");
      shape.setAttribute("class", "node-shape");
      if (node.type === "Atom") {
        shape.setAttribute("r", "31");
      } else if (node.type === "Alloy") {
        shape.setAttribute("points", "0,-34 48,0 0,34 -48,0");
      } else {
        shape.setAttribute("x", "-58");
        shape.setAttribute("y", "-29");
        shape.setAttribute("width", "116");
        shape.setAttribute("height", "58");
        shape.setAttribute("rx", "11");
      }
      const label = document.createElementNS(ns, "text");
      label.setAttribute("y", "-2");
      label.textContent = node.title.length > 18 ? `${node.title.slice(0, 17)}…` : node.title;
      const subtitle = document.createElementNS(ns, "text");
      subtitle.setAttribute("y", "14");
      subtitle.setAttribute("class", "node-subtitle");
      subtitle.textContent = `${node.type} · ${node.origin}`;
      const choose = () => selectMolecularNode(node.id);
      group.addEventListener("click", choose);
      group.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          choose();
        }
      });
      group.append(shape, label, subtitle);
      svg.append(group);
    });
    $("map-empty").hidden = Boolean(visible.length);
    const selected = filtered.find((node) => node.id === state.molecularNode);
    $("map-detail-title").textContent = selected?.title || "Choose a node";
    $("map-detail-statement").textContent = selected?.statement
      || "The map defaults to a bounded neighborhood, not an unreadable whole-vault graph.";
    const facts = $("map-detail-facts");
    facts.replaceChildren();
    const links = $("map-detail-links");
    links.replaceChildren();
    const openNote = $("map-open-note");
    openNote.hidden = !selected;
    openNote.dataset.path = selected?.path || "";
    $("map-note-preview").hidden = true;
    if (selected) {
      const receiptCount = (state.snapshot?.runs?.recent || []).filter(
        (run) => (run.affected_paths || []).includes(selected.path)
      ).length;
      [
        selected.type,
        `Origin: ${selected.origin}`,
        selected.verified ? "Verified" : "Not yet verified",
        `${selected.sources.length} source${selected.sources.length === 1 ? "" : "s"}`,
        `${selected.inbound_count} in · ${selected.outbound_count} out`,
        selected.orphan ? "Needs connection" : "Connected",
        `${receiptCount} recent receipt${receiptCount === 1 ? "" : "s"}`
      ].forEach((value) => facts.append(text("span", value)));
      [
        ["Derived from", selected.derived_from],
        ["Components", selected.components],
        ["Related", selected.related],
        ["Topics", selected.topics],
        ["Output", selected.intended_output ? [selected.intended_output] : []],
      ].forEach(([label, values]) => {
        if (values?.length) {
          links.append(text("p", `${label}: ${values.join(" · ")}`));
        }
      });
    }
    const list = $("molecular-node-list");
    list.replaceChildren();
    filtered.forEach((node) => {
      const button = text("button", node.title);
      button.type = "button";
      button.append(text("span", `${node.type} · ${humanize(node.origin)} · ${node.verified ? "Verified" : "Unverified"}`));
      button.addEventListener("click", () => selectMolecularNode(node.id));
      list.append(button);
    });
    if (!filtered.length) list.append(text("p", "No notes match these filters.", "subtle"));
  }

  function renderCases() {
    const list = $("case-list");
    list.replaceChildren();
    const cases = filteredCases();
    if (!cases.length) {
      list.append(text("div", "No cases in this view.", "empty-list"));
      return;
    }
    cases.forEach((item) => {
      const card = document.createElement("button");
      card.type = "button";
      card.className = `case-card${state.selected === item.case_id ? " selected" : ""}`;
      card.addEventListener("click", () => selectCase(item.case_id));
      const top = document.createElement("div");
      top.className = "case-card-top";
      const guard = item.interaction_guard || {};
      const badge = guard.locked
        ? "Obsidian edit pending"
        : item.waiting_for_librarian
          ? "Waiting for librarian"
        : item.status.replaceAll("_", " ");
      const targetTitle = text(
        "strong",
        item.review_card?.title || referenceTitle(item.target)
      );
      targetTitle.title = item.target;
      top.append(targetTitle, text("span", badge, `status-badge${guard.locked ? " locked" : ""}`));
      const context = `${humanize(item.case_type)} · ${humanize(item.priority)} risk · ${item.new_evidence_count} new evidence · ${item.dependency_count} dependencies`;
      card.append(top, text("p", context));
      const audit = `${item.originating_runs.length} run${item.originating_runs.length === 1 ? "" : "s"} · ${item.age_days == null ? "age unknown" : `${item.age_days}d old`} · r${item.case_revision}`;
      card.append(text("p", audit, "case-audit"));
      list.append(card);
    });
  }

  function renderRecentRuns() {
    const list = $("recent-run-list");
    list.replaceChildren();
    const runs = state.snapshot?.runs?.recent || [];
    if (!runs.length) {
      list.append(text("p", "No completed checkpoints yet.", "subtle"));
      return;
    }
    runs.slice(0, 8).forEach((run) => {
      const row = document.createElement("div");
      row.className = "recent-run";
      const copy = document.createElement("div");
      copy.append(
        text("strong", `${run.verdict} · ${run.goal}`),
        text("span", `${run.receipt_id} · Git ${run.git_status} · Memory ${run.memory_status} · ${elapsedLabel(run.started_at, run.finished_at)}`)
      );
      row.append(copy);
      if (run.undo_eligible) {
        const undo = text("button", "Undo", "undo-button");
        undo.type = "button";
        undo.addEventListener("click", () => undoReceipt(run.receipt_id, undo));
        row.append(undo);
      }
      list.append(row);
    });
  }

  function renderGuidance() {
    const panel = $("guidance-panel");
    const list = $("guidance-list");
    const entries = state.snapshot?.guidance?.guidance || [];
    const active = entries.filter((entry) => entry.status === "active");
    panel.hidden = !state.snapshot?.product?.memory_enabled || !entries.length;
    list.replaceChildren();
    entries.forEach((entry) => {
      const card = document.createElement("div");
      card.className = "guidance-card";
      card.append(
        text("strong", entry.feedback || entry.rationale || entry.guidance_id),
        text("span", `${entry.status} · ${entry.scope} · ${entry.memory_handling} · ${entry.guidance_id}`)
      );
      if (entry.status === "active") {
        const controls = document.createElement("div");
        controls.className = "guidance-actions";
        ["expire", "forget"].forEach((action) => {
          const button = text("button", action[0].toUpperCase() + action.slice(1));
          button.type = "button";
          button.addEventListener("click", () => manageGuidance(entry.guidance_id, action, null, button));
          controls.append(button);
        });
        const replacements = active.filter((candidate) => candidate.guidance_id !== entry.guidance_id);
        if (replacements.length) {
          const select = document.createElement("select");
          select.append(new Option("Supersede with…", ""));
          replacements.forEach((candidate) => select.append(new Option(candidate.feedback || candidate.guidance_id, candidate.guidance_id)));
          const button = text("button", "Supersede");
          button.type = "button";
          button.addEventListener("click", () => {
            if (!select.value) return;
            manageGuidance(entry.guidance_id, "supersede", select.value, button);
          });
          controls.append(select, button);
        }
        card.append(controls);
      }
      list.append(card);
    });
  }

  function renderDetail() {
    const payload = state.detail;
    $("empty-detail").hidden = Boolean(payload);
    $("case-detail").hidden = !payload;
    if (!payload) return;
    const item = payload.case;
    const preserveDraft = (
      state.renderedCaseId === item.case_id
      && state.renderedCaseRevision === item.case_revision
    );
    const reviewDraft = preserveDraft
      ? {
          feedback: $("feedback").value,
          scope: $("scope").value,
          skipMemory: $("skip-memory").checked,
          contradictionResolution: $("contradiction-resolution").value
        }
      : null;
    $("detail-type").textContent = humanize(item.case_type);
    $("detail-status").textContent = humanize(item.status);
    $("detail-target").textContent = referenceTitle(item.target);
    $("detail-target").title = item.target;
    $("detail-meta").textContent = `${item.case_id} · revision ${item.case_revision} · ${item.originating_runs.length} run${item.originating_runs.length === 1 ? "" : "s"}`;
    const facts = $("detail-facts");
    facts.replaceChildren(
      text("span", `${item.priority} risk`),
      text("span", `${item.new_evidence_count} new evidence`),
      text("span", `${item.dependency_count} dependencies`),
      text("span", item.age_days == null ? "age unknown" : `${item.age_days}d old`),
      text("span", `${payload.proposal?.source_refs?.length || 0} source refs`),
      text("span", payload.validation?.valid ? "Process validated" : "Validation pending"),
      text("span", payload.proposal?.agent?.model ? `AI: ${payload.proposal.agent.model}` : "Agent provenance unavailable")
    );
    if (item.decision?.actor) {
      const actorType = humanize(item.decision.actor_type || "unknown");
      const actorRole = humanize(item.decision.actor_role || "decision actor");
      facts.append(text("span", `${actorType} ${actorRole}: ${item.decision.actor}`));
    }
    const guard = item.interaction_guard || {};
    if (guard.locked) {
      facts.append(text("span", "Obsidian owns this review"));
    }
    const reasons = $("detail-reasons");
    const attention = item.review_card?.attention || {};
    $("detail-attention").textContent = attention.headline
      ? `Why paused: ${attention.headline} — ${attention.detail || "Review the proposal before applying it."}`
      : "Why paused: Human approval is required.";
    reasons.replaceChildren();
    item.reasons.forEach((reason) => reasons.append(
      text("div", `${humanize(reason.code)} — ${reason.message}`, "reason")
    ));
    const overlapView = $("overlap-view");
    const overlapCandidates = item.review_card?.overlap_candidates || [];
    overlapView.replaceChildren();
    overlapView.hidden = !overlapCandidates.length;
    if (overlapCandidates.length) {
      overlapView.append(
        text("strong", "This may already exist"),
        text("p", "Compare the closest Wiki page before approving a new one.")
      );
      overlapCandidates.forEach((path) => {
        const button = text("button", `Compare existing: ${referenceTitle(path)}`, "artifact-button");
        button.title = path;
        button.type = "button";
        button.addEventListener("click", () => {
          $("artifact-details").open = true;
          openArtifact(path);
        });
        overlapView.append(button);
      });
      if (overlapCandidates.length > 1) {
        const select = document.createElement("select");
        select.id = "overlap-target";
        select.setAttribute("aria-label", "Existing Wiki page to update");
        select.append(new Option("Choose a page to update…", ""));
        overlapCandidates.forEach((path) => select.append(new Option(referenceTitle(path), path)));
        overlapView.append(select);
      }
    }
    const interactionGuard = $("interaction-guard");
    interactionGuard.hidden = !guard.locked;
    interactionGuard.textContent = guard.locked
      ? `🔒 ${guard.message || "Obsidian Review input is waiting for sync."}`
      : "";
    const contradiction = payload.payload?.contradiction;
    const contradictionView = $("contradiction-view");
    contradictionView.replaceChildren();
    contradictionView.hidden = !contradiction;
    if (contradiction) {
      (contradiction.claims || []).forEach((claim) => {
        const card = document.createElement("div");
        card.className = "claim-card";
        card.append(text("strong", claim.text), text("span", `${claim.source} · ${claim.anchor}`));
        contradictionView.append(card);
      });
      if ((contradiction.likely_explanations || []).length) {
        const explanation = document.createElement("details");
        const summary = document.createElement("summary");
        summary.textContent = "Why both claims might exist";
        explanation.append(summary);
        contradiction.likely_explanations.forEach((item) => {
          explanation.append(text("p", item, "subtle"));
        });
        contradictionView.append(explanation);
      }
    }
    const resolutionRow = $("contradiction-resolution-row");
    const resolution = $("contradiction-resolution");
    resolution.replaceChildren();
    resolutionRow.hidden = !contradiction;
    if (contradiction) {
      resolution.append(new Option("Choose a typed resolution…", ""));
      (contradiction.resolution_choices || []).forEach((choice) => {
        resolution.append(new Option(choice.replaceAll("_", " "), choice));
      });
    }
    const diffs = $("diff-list");
    diffs.replaceChildren();
    (payload.diffs || []).forEach((entry) => {
      const block = document.createElement("div");
      block.className = "diff-block";
      const comparison = entry.comparison_path === "Previous proposal revision"
        ? " · requested revision only"
        : "";
      block.append(text("p", `${humanize(entry.operation)} · ${entry.path}${comparison}`, "diff-path"), text("pre", entry.diff || "No textual diff.", "diff"));
      diffs.append(block);
    });
    if (!payload.diffs?.length) diffs.append(text("p", "No proposal diff is available.", "subtle"));
    const reviewPath = (payload.artifact_refs?.review || []).find(
      (path) => typeof path === "string" && path.startsWith("Review/")
    );
    const proposalPreview = $("proposal-preview");
    const previewButton = $("proposal-preview-button");
    const sameOpenPreview = Boolean(
      reviewPath
      && proposalPreview.dataset.path === reviewPath
      && !proposalPreview.hidden
    );
    previewButton.hidden = !reviewPath;
    previewButton.dataset.path = reviewPath || "";
    previewButton.textContent = sameOpenPreview ? "Hide full proposal" : "Read full proposal";
    if (!sameOpenPreview) {
      proposalPreview.hidden = true;
      proposalPreview.textContent = "";
      proposalPreview.dataset.path = reviewPath || "";
    }
    const obsidianLink = $("proposal-obsidian-link");
    const vaultName = state.snapshot?.product?.vault_name;
    const obsidianPaneType = state.snapshot?.product?.presentation?.obsidian_open_mode || "split";
    obsidianLink.hidden = !(reviewPath && vaultName);
    obsidianLink.href = reviewPath && vaultName
      ? `obsidian://open?vault=${encodeURIComponent(vaultName)}&file=${encodeURIComponent(vaultNotePath(reviewPath))}&paneType=${encodeURIComponent(obsidianPaneType)}`
      : "#";
    obsidianLink.setAttribute("aria-label", reviewPath
      ? `Open the full proposal ${reviewPath} in Obsidian`
      : "Open the full proposal in Obsidian");
    renderEvidence(payload);
    renderValidation(payload.validation || {});
    const artifactLinks = $("artifact-links");
    artifactLinks.replaceChildren();
    Object.entries(payload.artifact_refs || {}).forEach(([layer, paths]) => {
      (paths || []).forEach((path) => {
        const button = text("button", `Open ${layer}: ${path}`, "artifact-button");
        button.type = "button";
        button.addEventListener("click", () => openArtifact(path));
        artifactLinks.append(button);
      });
    });
    if (!artifactLinks.children.length) artifactLinks.append(text("p", "No linked artifact is available.", "subtle"));
    $("artifact-preview").hidden = true;
    const memory = payload.memory;
    renderMemorySentence(payload);
    $("technical-json").textContent = JSON.stringify(payload, null, 2);
    $("skip-memory-row").hidden = !state.snapshot?.product?.memory_enabled && !memory;
    $("skip-memory").checked = reviewDraft?.skipMemory || false;
    $("feedback").value = reviewDraft?.feedback || "";
    if (reviewDraft?.scope) {
      $("scope").value = reviewDraft.scope;
    }
    if (
      contradiction
      && reviewDraft?.contradictionResolution
      && Array.from(resolution.options).some(
        (option) => option.value === reviewDraft.contradictionResolution
      )
    ) {
      resolution.value = reviewDraft.contradictionResolution;
    }
    state.renderedCaseId = item.case_id;
    state.renderedCaseRevision = item.case_revision;
    renderFeedbackImpact();
    const learningProposal = item.case_type === "learning_proposal";
    const molecularProposal = (item.review_domain || "wiki") === "molecular_zettelkasten";
    const migrationProposal = item.case_type === "upgrade_collision";
    const reviewChoices = $("review-choices");
    const choices = item.review_card?.choices || [];
    reviewChoices.replaceChildren();
    reviewChoices.hidden = !choices.length;
    choices.forEach((choice, index) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = index === 0 ? "primary" : choice.action === "defer" ? "ghost" : "secondary";
      button.append(text("strong", choice.label), text("span", choice.description || ""));
      button.addEventListener("click", async () => {
        let feedback = choice.feedback || null;
        if (item.review_card?.choice_type === "overlap" && choice.id === "update_existing") {
          const selected = choice.target || document.getElementById("overlap-target")?.value;
          if (!selected) {
            $("action-status").textContent = "Choose the existing Wiki page you want to update first.";
            document.getElementById("overlap-target")?.focus();
            return;
          }
          feedback = `Update the existing Wiki page \`${selected}\` instead of creating a separate page.`;
        }
        if (feedback) $("feedback").value = feedback;
        if (item.review_card?.choice_type === "contradiction") {
          $("contradiction-resolution").value = choice.id;
        }
        await decide(choice.action);
      });
      reviewChoices.append(button);
    });
    // These controls need stable identities because migration review changes
    // data-action temporarily and the same case may render again after refresh.
    const approveButton = $("approve-action");
    approveButton.dataset.action = "approve";
    approveButton.hidden = false;
    approveButton.textContent = learningProposal
      ? "Activate"
      : molecularProposal
        ? "Promote"
        : "Approve";
    const modifyButton = $("modify-action");
    modifyButton.dataset.action = "modify";
    modifyButton.textContent = item.status === "stale"
      ? "Refresh case"
      : molecularProposal
        ? "Revise candidate"
        : "Prepare update";
    const useV2Button = $("use-v2-action");
    const keepMineButton = $("keep-mine-action");
    const rejectButton = $("reject-action");
    const deferButton = document.querySelector('[data-action="defer"]');
    [approveButton, modifyButton, deferButton].forEach((button) => {
      delete button.dataset.resolution;
    });
    deferButton.textContent = "Defer";
    useV2Button.hidden = true;
    keepMineButton.hidden = true;
    rejectButton.hidden = false;
    $("advanced-actions").hidden = choices.length > 0;
    if (migrationProposal) {
      const migration = payload.migration || item.migration || {};
      approveButton.textContent = "Apply merge";
      approveButton.hidden = !migration.merge_ready;
      modifyButton.dataset.action = "prepare_merge";
      modifyButton.textContent = migration.binary
        ? "Merge unavailable"
        : "Prepare merge";
      modifyButton.disabled = Boolean(migration.binary);
      useV2Button.hidden = false;
      keepMineButton.hidden = false;
      rejectButton.hidden = true;
    } else if (
      item.case_type === "contradiction"
      && ["keep_both", "not_a_contradiction", "decide_later"].every(
        (choice) => (contradiction?.resolution_choices || []).includes(choice)
      )
    ) {
      approveButton.textContent = "Keep both";
      approveButton.dataset.resolution = "keep_both";
      modifyButton.textContent = "Not a contradiction";
      modifyButton.dataset.resolution = "not_a_contradiction";
      deferButton.textContent = "Decide later";
      deferButton.dataset.resolution = "decide_later";
      rejectButton.hidden = true;
      resolutionRow.hidden = true;
    }
    $("feedback-label").textContent = molecularProposal
      ? "Feedback on this learning candidate"
      : "Feedback for the librarian";
    $("action-status").textContent = guard.locked
      ? "Sync the Obsidian Review note first; the rail will unlock automatically."
      : item.status === "stale"
      ? "Refresh is required before acting."
      : learningProposal
        ? "Activation rechecks the target, evidence, replay fixtures, and authority boundary."
        : migrationProposal
          ? (
              payload.migration?.binary
                ? "Binary files cannot be merged. Keep your version or adopt v2."
                : payload.migration?.merge_ready
                  ? "The merged candidate is frozen and ready for explicit approval."
                  : "Keep your version, adopt v2, or prepare a reviewable merge."
            )
        : "";
    document.querySelectorAll(".actions button, .review-choices button").forEach((button) => {
      button.disabled = guard.locked || item.status === "resolved" || item.status === "stale";
    });
    if (migrationProposal && payload.migration?.binary) {
      modifyButton.disabled = true;
    }
  }

  function renderMigrationPrompt() {
    const migration = state.snapshot?.migration;
    const visible = Boolean(
      migration?.prompt_pending
      && migration.active > 0
      && migration.status !== "rolled_back"
    );
    $("migration-prompt").hidden = !visible;
    $("migration-backdrop").hidden = !visible;
    if (!visible) return;
    $("migration-summary").textContent = (
      `${migration.active} preserved customization`
      + `${migration.active === 1 ? "" : "s"} need`
      + `${migration.active === 1 ? "s" : ""} a decision. `
      + "You can review now or continue using the wiki and return later."
    );
    $("migration-status").textContent = "";
  }

  function activateUpgradeFilter() {
    state.knowledgeSystem = "wiki";
    state.filter = "upgrade";
    document.querySelectorAll("#filters .filter").forEach((button) => {
      button.classList.toggle("active", button.dataset.filter === "upgrade");
    });
    renderLayers();
    renderCases();
  }

  async function migrationPromptAction(choice) {
    const migration = state.snapshot?.migration;
    if (!migration?.upgrade_id) return;
    const buttons = document.querySelectorAll(".migration-actions button");
    buttons.forEach((button) => {
      button.disabled = true;
    });
    $("migration-status").textContent = choice === "rollback"
      ? "Checking the upgrade rollback…"
      : "Saving your choice…";
    try {
      if (choice === "rollback") {
        await api("/api/migration/rollback", {
          method: "POST",
          body: JSON.stringify({ upgrade_id: migration.upgrade_id })
        });
        $("migration-title").textContent = "Upgrade rolled back safely";
        $("migration-summary").textContent = "Your pre-upgrade files were restored. You can close this rail.";
        $("migration-status").textContent = "";
        return;
      }
      await api("/api/migration/acknowledge", {
        method: "POST",
        body: JSON.stringify({
          upgrade_id: migration.upgrade_id,
          choice
        })
      });
      await refresh();
      if (choice === "review_now") {
        activateUpgradeFilter();
        const first = (state.snapshot?.cases || []).find(
          (item) => item.case_type === "upgrade_collision"
            && item.status !== "resolved"
        );
        if (first) await selectCase(first.case_id);
      }
    } catch (error) {
      $("migration-status").textContent = error.message;
    } finally {
      buttons.forEach((button) => {
        button.disabled = false;
      });
    }
  }

  async function selectCase(caseId) {
    state.selected = caseId;
    state.requestedCaseId = caseId;
    history.replaceState({}, "", `/?case=${encodeURIComponent(caseId)}`);
    renderCases();
    $("action-status").textContent = "Loading case…";
    try {
      state.detail = await api(`/api/cases/${encodeURIComponent(caseId)}`);
      state.companionDetail = state.detail;
      renderDetail();
      renderCompanion();
    } catch (error) {
      $("action-status").textContent = error.message;
      $("companion-action-status").textContent = error.message;
    }
  }

  async function refresh() {
    if (state.locationRestart) return;
    if (!state.connected) {
      $("connection-pill").dataset.status = "connecting";
      $("live-label").textContent = state.snapshot ? "Reconnecting" : "Connecting";
    }
    try {
      const previousGraph = state.snapshot?.molecular?.graph || null;
      const previousPolicy = state.snapshot?.practice?.molecular_workbench?.policy_hash;
      const previousIndex = state.snapshot?.practice?.index_fingerprint;
      const nextSnapshot = await api("/api/state");
      if (state.locationRestart) return;
      const nextPolicy = nextSnapshot.practice?.molecular_workbench?.policy_hash;
      const nextIndex = nextSnapshot.practice?.index_fingerprint;
      if (
        previousGraph
        && previousPolicy
        && previousPolicy === nextPolicy
        && previousIndex
        && previousIndex === nextIndex
      ) {
        nextSnapshot.molecular.graph = previousGraph;
        nextSnapshot.molecular.scan_performed = true;
      }
      state.snapshot = nextSnapshot;
      applyPresentation(state.snapshot.product?.presentation || {});
      normalizeKnowledgeDomain();
      const requested = state.requestedCaseId
        && state.snapshot.cases.find((item) => item.case_id === state.requestedCaseId);
      const selected = state.selected
        && state.snapshot.cases.find((item) => item.case_id === state.selected);
      const fallback = companionCase();
      const next = requested || selected || fallback;
      if (next && next.case_id !== state.selected) state.selected = next.case_id;
      $("live-label").textContent = "Local · connected";
      $("connection-pill").dataset.status = "connected";
      state.connected = true;
      renderInboxAvailability();
      $("connection-panel").hidden = true;
      renderLayers();
      if (
        state.knowledgeSystem === "molecular_zettelkasten"
        && $("molecular-map-disclosure").open
      ) {
        loadMolecularMap();
      }
      renderMigrationPrompt();
      renderConsolidationOffer();
      const completedMove = sessionStorage.getItem("llmWikiRailCompletedMove");
      if (completedMove) {
        sessionStorage.removeItem("llmWikiRailCompletedMove");
        const health = await api("/api/health");
        if (health.handoff_receipt === completedMove) showConsolidationCompletion(health.library_root, "connected");
      }
      if (!$("update-dialog").hidden) await loadProductUpdate();
      renderCases();
      renderRecentRuns();
      renderGuidance();
      if (
        state.selected
        && state.snapshot.cases.some(
          (item) =>
            item.case_id === state.selected
        )
      ) {
        state.detail = await api(`/api/cases/${encodeURIComponent(state.selected)}`);
        state.companionDetail = state.detail;
        renderDetail();
        renderCompanion();
      }
    } catch (error) {
      if (state.locationRestart) return;
      state.connected = false;
      renderInboxAvailability();
      $("live-label").textContent = "Disconnected";
      $("connection-pill").dataset.status = "disconnected";
      $("run-state").textContent = "Rail unavailable";
      $("run-detail").textContent = error.message;
      $("connection-detail").textContent = `${error.message}. Your selected review and unsent feedback remain in this browser.`;
      $("connection-panel").hidden = false;
    }
  }

  async function decide(action) {
    const detail = state.detail;
    if (!detail) return;
    if (detail.case.interaction_guard?.locked) {
      $("action-status").textContent = "Sync the pending Obsidian edit before using rail controls.";
      $("companion-action-status").textContent = "Sync the pending Obsidian edit before using rail controls.";
      return;
    }
    const contradictionResolution = $("contradiction-resolution").value || null;
    let feedback = $("feedback").value.trim();
    if (
      action === "modify"
      && !feedback
      && contradictionResolution === "not_a_contradiction"
    ) {
      feedback = "Revise the proposal to preserve compatible or context-dependent claims without marking them contested, then stop for approval again.";
      $("feedback").value = feedback;
    }
    if (action === "modify" && !feedback) {
      if (detail.case.status === "stale") {
        $("feedback").value = "Refresh this case against the current target and prepare a newly validated proposal.";
      } else {
        $("action-status").textContent = "Describe the update you want first.";
        $("companion-action-status").textContent = "Describe the update you want first.";
        $("feedback").focus();
        return;
      }
    }
    document.querySelectorAll(".actions button, .review-choices button").forEach((button) => button.disabled = true);
    $("action-status").textContent = "Recording decision and revalidating…";
    $("companion-action-status").textContent = "Recording decision and revalidating…";
    const item = detail.case;
    const resolvedFeedback = $("feedback").value.trim();
    if (item.case_type === "contradiction" && ["approve", "modify"].includes(action) && !contradictionResolution) {
      $("action-status").textContent = "Choose a typed contradiction resolution first.";
      $("companion-action-status").textContent = "Choose a typed contradiction resolution first.";
      document.querySelectorAll(".actions button, .review-choices button").forEach((button) => button.disabled = false);
      return;
    }
    const body = {
      action,
      expected_revision: item.case_revision,
      etag: item.etag,
      proposal_revision: item.proposal_revision,
      idempotency_key: `rail_${crypto.randomUUID()}`,
      actor: "human",
      feedback: resolvedFeedback || null,
      rationale: resolvedFeedback || null,
      scope: $("scope").value,
      contradiction_resolution: contradictionResolution,
      memory_preference: $("skip-memory").checked ? "skip" : "default"
    };
    try {
      const endpoint = item.case_type === "learning_proposal" && action === "approve"
        ? "activate"
        : "decide";
      const result = await api(`/api/cases/${encodeURIComponent(item.case_id)}/${endpoint}`, {
        method: "POST",
        body: JSON.stringify(body)
      });
      const receipt = result.receipt || {};
      const confirmation = result.confirmation || {};
      const confirmationMessage = confirmation.headline
        ? `${confirmation.headline} · ${confirmation.detail}${confirmation.receipt_id ? ` · ${confirmation.receipt_id}` : ""}`
        : result.idempotent_replay
          ? "Decision already recorded."
          : `Decision recorded · ${receipt.receipt_id || "receipt pending"} · Git ${receipt.git?.status || "unavailable"}.`;
      state.selected = null;
      state.requestedCaseId = null;
      state.detail = null;
      state.companionDetail = null;
      history.replaceState({}, "", "/");
      await refresh();
      $("action-status").textContent = confirmationMessage;
      $("companion-action-status").textContent = confirmationMessage;
      $("companion-status").textContent = confirmationMessage;
      const reviewTop = state.railView === "studio"
        ? $("companion-review")
        : $("detail-panel");
      reviewTop?.scrollIntoView({
        behavior: document.body.dataset.motion === "reduced" ? "auto" : "smooth",
        block: "start",
      });
    } catch (error) {
      const errorMessage = error.payload?.markdown_pending
        ? "Obsidian edits are pending. Sync them before using rail controls."
        : error.payload?.stale
          ? "This case changed. Refresh and review it again."
          : error.message;
      $("action-status").textContent = errorMessage;
      await refresh();
      $("companion-action-status").textContent = errorMessage;
      $("companion-status").textContent = errorMessage;
    }
  }

  async function openCompanionDetails() {
    const item = state.companionDetail?.case || companionCase();
    if (!item) return;
    setRailView("dashboard");
    await selectCase(item.case_id);
    $("detail-panel").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  async function companionDecision() {
    const payload = state.companionDetail;
    const option = state.companionDecision;
    if (!payload || !option || payload.case.interaction_guard?.locked) return;
    state.detail = payload;
    let feedback = $("companion-feedback").value.trim() || option.feedback || "";
    if (payload.case.review_card?.choice_type === "overlap" && option.id === "update_existing") {
      const selected = option.target || $("companion-overlap-target")?.value;
      if (!selected) {
        $("companion-action-status").textContent = "Choose the existing Wiki page you want to update.";
        $("companion-overlap-target")?.focus();
        return;
      }
      feedback = `Update the existing Wiki page \`${selected}\` instead of creating a separate page.`;
    }
    $("feedback").value = feedback;
    if (payload.case.review_card?.choice_type === "contradiction") {
      $("contradiction-resolution").value = option.id;
    }
    if (option.action === "modify" && !feedback && payload.case.status !== "stale") {
      $("companion-action-status").textContent = "Briefly describe the revision you want first.";
      $("companion-feedback").focus();
      return;
    }
    $("companion-action-status").textContent = "Recording your decision against the exact revision…";
    $("companion-confirm").disabled = true;
    await decide(option.action);
  }

  function pendingReviewRepair(item) {
    const plan = state.reviewRepairPlan;
    if (plan && item?.interaction_guard?.locked
      && item.interaction_guard.state !== "markdown_pending"
      && plan.case_id === item.case_id
      && plan.case_revision === item.case_revision && plan.case_etag === item.etag) return plan;
    state.reviewRepairPlan = null;
    return null;
  }

  function repairPlanMessage(plan) {
    return `Preserve ${Object.keys(plan.input_hashes).join(', ')}; regenerate ${plan.projection_path}. Plan ${plan.plan_sha256}. Candidate prose stays in Review.`;
  }

  async function repairObsidianProjection(button) {
    const item = state.companionDetail?.case;
    if (!item || state.reviewRepairBusy) return;
    state.reviewRepairBusy = true;
    button.disabled = true;
    let statusMessage = null;
    try {
      const plan = pendingReviewRepair(item);
      const result = await api(`/api/cases/${encodeURIComponent(item.case_id)}/repair-markdown`, {
        method: 'POST', body: JSON.stringify(plan
          ? { operation: 'apply', plan_sha256: plan.plan_sha256 }
          : { operation: 'preview' }) });
      if (!plan) {
        const current = state.companionDetail?.case;
        if (!current || current.case_id !== result.case_id
          || current.case_revision !== result.case_revision || current.etag !== result.case_etag) {
          throw new Error('This case changed. Preview preservation and repair again.');
        }
        state.reviewRepairPlan = result;
      } else {
        state.reviewRepairPlan = null;
        await refresh();
        statusMessage = `Local draft preserved and projection repaired. Receipt ${result.receipt.receipt_id}.`;
      }
    } catch (error) {
      state.reviewRepairPlan = null;
      button.textContent = 'Preview preservation and repair';
      statusMessage = error.message;
    } finally {
      state.reviewRepairBusy = false;
      button.disabled = false;
      renderCompanion();
      if (statusMessage) $("companion-action-status").textContent = statusMessage;
    }
  }

  async function preserveAndRejectDraft(button) {
    const item = state.companionDetail?.case;
    if (!item?.interaction_guard?.input_hashes) return;
    button.disabled = true;
    try {
      const result = await api(`/api/cases/${encodeURIComponent(item.case_id)}/decide`, {
        method: 'POST', body: JSON.stringify({ action: 'reject', preserve_draft: true,
          input_hashes: item.interaction_guard.input_hashes, expected_revision: item.case_revision,
          etag: item.etag, proposal_revision: item.proposal_revision,
          idempotency_key: `rail_${crypto.randomUUID()}`, actor: 'human' }) });
      await refresh();
      $('companion-action-status').textContent = result.confirmation?.detail || 'Draft preserved locally and proposal rejected.';
    } catch (error) {
      button.disabled = false;
      $('companion-action-status').textContent = error.message;
    }
  }

  async function prepareObsidianRevision(button) {
    const payload = state.companionDetail;
    if (!payload?.case) return;
    button.disabled = true;
    button.textContent = "Preparing revision…";
    $("companion-action-status").textContent = "Importing the exact Obsidian edit into the canonical review case…";
    try {
      const result = await api(`/api/cases/${encodeURIComponent(payload.case.case_id)}/sync-markdown`, {
        method: "POST",
        body: JSON.stringify({
          expected_revision: payload.case.case_revision,
          etag: payload.case.etag,
          proposal_revision: payload.case.proposal_revision,
          idempotency_key: `rail_${crypto.randomUUID()}`,
          actor: "human",
        }),
      });
      await refresh();
      $("companion-action-status").textContent = result.confirmation?.detail
        || "The Obsidian edit is now a new exact revision and remains in Review.";
    } catch (error) {
      button.disabled = false;
      button.textContent = "Prepare edited revision";
      $("companion-action-status").textContent = error.payload?.stale
        ? "This review changed first. Refresh it before importing the Obsidian edit."
        : error.message;
    }
  }

  async function openArtifact(path) {
    const preview = $("artifact-preview");
    preview.hidden = false;
    preview.textContent = `Opening ${path}…`;
    try {
      const payload = await api(`/api/artifact?path=${encodeURIComponent(path)}`);
      preview.textContent = `${payload.path}\n\n${payload.content}`;
    } catch (error) {
      preview.textContent = error.message;
    }
  }

  async function openProposalPreview(forceOpen = false) {
    const button = $("proposal-preview-button");
    const preview = $("proposal-preview");
    const path = button.dataset.path;
    if (!path) return;
    if (!forceOpen && !preview.hidden) {
      preview.hidden = true;
      button.textContent = "Read full proposal";
      return;
    }
    $("proposal-details").open = true;
    preview.hidden = false;
    button.textContent = "Hide full proposal";
    const proposed = (state.detail?.proposed_changes || [])
      .filter((change) => typeof change.content === "string")
      .map((change) => {
        const heading = (state.detail?.proposed_changes || []).length > 1
          ? `${change.path}\n${"─".repeat(Math.min(72, change.path.length))}\n\n`
          : "";
        return `${heading}${change.content}`;
      })
      .join("\n\n");
    if (proposed) {
      preview.dataset.path = path;
      preview.textContent = proposed;
      $("detail-panel").scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }
    preview.textContent = `Opening ${path}…`;
    try {
      const payload = await api(`/api/artifact?path=${encodeURIComponent(path)}`);
      preview.dataset.path = path;
      preview.textContent = payload.content;
      $("detail-panel").scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) {
      preview.textContent = error.message;
    }
  }

  async function undoReceipt(receiptId, button) {
    button.disabled = true;
    button.textContent = "Undoing…";
    try {
      const result = await api(`/api/receipts/${encodeURIComponent(receiptId)}/undo`, {
        method: "POST",
        body: JSON.stringify({ idempotency_key: `rail_${crypto.randomUUID()}` })
      });
      button.textContent = result.idempotent_replay ? "Already undone" : "Undone";
      await refresh();
    } catch (error) {
      button.textContent = error.payload?.stale ? "Changed — cannot undo" : "Undo failed";
      button.title = error.message;
    }
  }

  async function manageGuidance(guidanceId, action, replacementGuidanceId, button) {
    button.disabled = true;
    const original = button.textContent;
    button.textContent = "Recording…";
    try {
      await api(`/api/guidance/${encodeURIComponent(guidanceId)}/manage`, {
        method: "POST",
        body: JSON.stringify({
          action,
          actor: "human",
          rationale: `Explicit ${action} from the local browser rail.`,
          replacement_guidance_id: replacementGuidanceId,
          idempotency_key: `rail_${crypto.randomUUID()}`
        })
      });
      await refresh();
    } catch (error) {
      button.textContent = "Failed";
      button.title = error.message;
      button.disabled = false;
      setTimeout(() => {
        button.textContent = original;
      }, 2500);
    }
  }

  document.querySelectorAll(".filter").forEach((button) => {
    button.addEventListener("click", () => {
      document.querySelectorAll(".filter").forEach((item) => {
        item.classList.toggle("active", item.dataset.filter === button.dataset.filter);
      });
      state.filter = button.dataset.filter;
      renderCases();
    });
  });
  document.querySelectorAll(".product-tab").forEach((button) => {
    button.addEventListener("click", () => switchKnowledgeSystem(button.dataset.domain));
    button.addEventListener("keydown", (event) => {
      if (!['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
      event.preventDefault();
      const tabs = Array.from(document.querySelectorAll('.product-tab')).filter((item) => !item.hidden);
      const next = tabs[(tabs.indexOf(button) + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length];
      next.focus();
      switchKnowledgeSystem(next.dataset.domain);
    });
  });
  ["content-filter", "operation-filter", "lane-filter"].forEach((id) => {
    $(id).addEventListener("change", async (event) => {
      if (id === "content-filter") state.contentFilter = event.target.value;
      if (id === "operation-filter") state.operationFilter = event.target.value;
      if (id === "lane-filter") state.laneFilter = event.target.value;
      const matches = activeDecisionCases();
      if (!state.selected || !matches.some((item) => item.case_id === state.selected)) {
        state.selected = matches[0]?.case_id || null;
        state.detail = null;
        state.companionDetail = null;
      }
      renderCases();
      if (state.selected) {
        await selectCase(state.selected);
      } else {
        state.requestedCaseId = null;
        history.replaceState({}, "", "/");
        renderDetail();
        renderCompanion();
      }
    });
  });
  $("map-origin").addEventListener("change", (event) => {
    state.molecularOrigin = event.target.value;
    state.molecularNode = null;
    renderMolecular();
  });
  $("map-type").addEventListener("change", (event) => {
    state.molecularType = event.target.value;
    state.molecularNode = null;
    renderMolecular();
  });
  $("map-open-note").addEventListener("click", async (event) => {
    const preview = $("map-note-preview");
    preview.hidden = false;
    preview.textContent = "Loading local note…";
    try {
      const payload = await api(
        `/api/artifact?path=${encodeURIComponent(event.currentTarget.dataset.path)}`
      );
      preview.textContent = payload.content;
    } catch (error) {
      preview.textContent = error.message;
    }
  });
  $("garden-explore-reload").addEventListener("click", () => loadExplore("garden"));
  $("molecular-explore-reload").addEventListener("click", () => loadExplore("molecular"));
  $("garden-advisor").addEventListener("toggle", (event) => {
    if (event.currentTarget.open && !state.explore.garden) loadExplore("garden");
  });
  $("molecular-advisor").addEventListener("toggle", (event) => {
    if (event.currentTarget.open && !state.explore.molecular) loadExplore("molecular");
  });
  $("molecular-map-disclosure").addEventListener("toggle", (event) => {
    if (event.currentTarget.open) loadMolecularMap();
  });
  $("workbench-create").addEventListener("click", startWorkbenchHandoff);
  $("garden-explore-more").addEventListener("click", () => showMoreExplore("garden"));
  $("molecular-explore-more").addEventListener("click", () => showMoreExplore("molecular"));
  document.querySelectorAll("[data-explore-focus]").forEach((button) => {
    button.addEventListener("click", () => {
      const key = button.dataset.exploreSystem;
      state.exploreFocus[key] = button.dataset.exploreFocus;
      state.exploreVisible[key] = 5;
      renderExplore(key);
    });
  });
  $("access-check-button").addEventListener("click", checkNoteAccess);
  $("access-check-path").addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      checkNoteAccess();
    }
  });
  document.querySelectorAll(".actions button").forEach((button) => {
    button.addEventListener("click", () => {
      if (button.dataset.resolution) {
        $("contradiction-resolution").value = button.dataset.resolution;
      }
      decide(button.dataset.action);
    });
  });
  $("refresh").addEventListener("click", refresh);
  $("dashboard-refresh").addEventListener("click", refresh);
  $("settings-toggle").addEventListener("click", () => openSettings("general"));
  $("settings-update").addEventListener("click", openUpdateDialog);
  $("update-close").addEventListener("click", closeUpdateDialog);
  $("update-backdrop").addEventListener("click", closeUpdateDialog);
  $("update-review").addEventListener("click", () => {
    closeUpdateDialog();
    closeSettings();
    refresh();
  });
  document.querySelectorAll("[data-update-action]").forEach((button) => {
    button.addEventListener("click", () => {
      const action = button.dataset.updateAction;
      if (["authorize", "stage"].includes(action)) {
        continueWithPatreon(action);
      } else if (action === "preview") {
        resumeStagedPreview();
      } else {
        runProductUpdate(action);
      }
    });
  });
  $("update-local-file").addEventListener("change", (event) => {
    stageLocalUpdate(event.target.files?.[0]);
  });
  $("expansions-refresh").addEventListener("click", loadExpansions);
  $("expansion-detail-close").addEventListener("click", () => {
    state.expansionSelected = null;
    state.expansionPlan = null;
    state.expansionAction = null;
    renderExpansions();
  });
  $("expansion-confirm").addEventListener("click", confirmExpansion);
  $("expansion-location-confirmed").addEventListener("change", renderExpansions);
  for (const id of ["expansion-binding-mode", "expansion-replace-connection"]) $(id).addEventListener("change", () => { state.expansionPlan = null; $("expansion-location-confirmed").checked = false; renderExpansions(); });
  $("expansion-repreview").addEventListener("click", () => { if (state.expansionSelected && state.expansionRequestedAction) previewExpansion(state.expansionSelected, state.expansionRequestedAction, true); });
  $("expansion-move-first").addEventListener("click", async () => {
    state.expansionPlan = null; state.expansionAction = null; renderExpansions();
    if (!await openSettings("components")) return;
    $("organization-setup").open = true;
    $("organization-operation").value = state.expansions?.connection?.outer_library === state.expansions?.connection?.llm_wiki_root ? "library_consolidation" : "library_relocation";
    if ($("organization-operation").value === "library_consolidation") openConsolidationReview($("organization-preview"));
    else $("organization-destination").focus();
    $("organization-status").textContent = "Review the destination/name and close writers first. After a completed move, close this Studio, reopen it at the destination, and review a fresh Librarian connection. Nothing has been installed or moved by this button.";
  });
  $("expansion-first-source").addEventListener("click", () => openSettings("guide"));

  $("guide-toggle").addEventListener("click", () => openSettings("guide"));
  $("theme-toggle").addEventListener("click", toggleTheme);
  $("journey-guide-next").addEventListener("click", () => {
    updateJourney(activeJourney()?.started ? "advance" : "start");
  });
  $("journey-guide-dismiss").addEventListener("click", () => updateJourney("dismiss"));
  $("settings-resume-journey").addEventListener("click", () => updateJourney("resume"));
  $("settings-restart-journey").addEventListener("click", () => updateJourney("restart"));
  document.querySelectorAll("[data-revision-actor]").forEach((button) => {
    button.addEventListener("click", () => confirmRevisionAttribution(button.dataset.revisionActor));
  });
  $("settings-close").addEventListener("click", closeSettings);
  $("settings-cancel").addEventListener("click", closeSettings);
  $("settings-backdrop").addEventListener("click", closeSettings);
  $("molecular-adoption").addEventListener("toggle", (event) => {
    if (event.currentTarget.open && !state.adoptions) loadMolecularAdoptions();
  });
  $("settings-form").addEventListener("submit", applySettings);
  $("settings-form").addEventListener("input", renderSettingsPreview);
  document.querySelectorAll("[data-guide-path]").forEach((button) => {
    button.addEventListener("click", () => openGuideArtifact(button.dataset.guidePath));
  });
  document.querySelectorAll(".settings-tab").forEach((button) => {
    button.addEventListener("click", () => setSettingsTab(button.dataset.settingsTab));
    button.addEventListener("keydown", (event) => {
      if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
      event.preventDefault();
      const tabs = Array.from(document.querySelectorAll(".settings-tab"));
      const offset = event.key === "ArrowRight" ? 1 : -1;
      const next = tabs[(tabs.indexOf(button) + offset + tabs.length) % tabs.length];
      setSettingsTab(next.dataset.settingsTab);
      next.focus();
    });
  });
  $("migration-review-now").addEventListener(
    "click",
    () => migrationPromptAction("review_now")
  );
  $("migration-later").addEventListener(
    "click",
    () => migrationPromptAction("later")
  );
  $("migration-rollback").addEventListener(
    "click",
    () => migrationPromptAction("rollback")
  );
  $("scope").addEventListener("change", renderFeedbackImpact);
  $("copy-expansion-diagnostic").addEventListener("click", copyExpansionDiagnostic);
  $("copy-technical").addEventListener("click", async () => {
    const button = $("copy-technical");
    try {
      await navigator.clipboard.writeText($("technical-json").textContent);
      button.textContent = "Copied";
    } catch (_error) {
      button.textContent = "Select and copy below";
      $("technical-json").focus();
    }
    setTimeout(() => {
      button.textContent = "Copy audit JSON";
    }, 1800);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && $("consolidation-dialog").open) return;
    if (event.key === "Escape" && !$("update-dialog").hidden) {
      closeUpdateDialog();
      return;
    }
    if (event.key === "Escape" && !$("knowledge-peek").hidden) {
      closeKnowledgePeek();
      return;
    }
    if (event.key === "Escape" && !$("settings-drawer").hidden) {
      closeSettings();
    }
    if (event.key === "Escape" && !$("companion-popover").hidden) {
      closeCompanionPopover();
    }
    if (event.key === "Escape" && !$("companion-inbox").hidden) {
      closeCompanionInbox();
    }
  });
  document.querySelectorAll(".rail-view-tab").forEach((button) => {
    button.addEventListener("click", () => setRailView(button.dataset.railView));
  });
  $("companion-confirm").addEventListener("click", companionDecision);
  $("companion-feedback").addEventListener("input", updateCompanionConfirm);
  $("companion-previous").addEventListener("click", () => moveCompanion(-1));
  $("companion-next").addEventListener("click", () => moveCompanion(1));
  $("companion-inbox-toggle").addEventListener("click", openCompanionInbox);
  $("companion-inbox-close").addEventListener("click", closeCompanionInbox);
  $("companion-context").addEventListener("click", () => openCompanionPopover("context"));
  $("companion-why").addEventListener("click", () => openCompanionPopover("why"));
  document.querySelectorAll("[data-popover]").forEach((button) => {
    button.addEventListener("click", () => openCompanionPopover(button.dataset.popover, button));
  });
  $("companion-popover-close").addEventListener("click", closeCompanionPopover);
  $("companion-popover-backdrop").addEventListener("click", closeCompanionPopover);
  $("knowledge-peek-close").addEventListener("click", closeKnowledgePeek);
  $("knowledge-peek-backdrop").addEventListener("click", closeKnowledgePeek);
  $("knowledge-peek-review").addEventListener("click", async (event) => {
    const caseId = event.currentTarget.dataset.caseId;
    if (!caseId) return;
    closeKnowledgePeek(false);
    await selectCase(caseId);
  });
  $("companion-view-modes").querySelectorAll("button").forEach((button) => {
    button.addEventListener("click", () => {
      state.companionView = button.dataset.view;
      $("companion-view-modes").querySelectorAll("button").forEach((item) => {
        item.classList.toggle("active", item === button);
      });
      renderCompanionChange(state.companionDetail);
    });
  });
  $("companion-details").addEventListener("click", openCompanionDetails);
  for (const component of ["garden", "molecular"]) {
    for (const action of ["preview", "apply"]) $(`${component}-setup-${action}`).addEventListener("click", () => componentAction(component, action));
    for (const field of ["choice", "location", ...(component === "garden" ? ["home", "quiesced"] : [])]) $(`${component}-setup-${field}`).addEventListener("input", () => { state.componentPlans[component] = null; $(`${component}-setup-apply`).disabled = true; componentFields(component); });
    if (component === "garden") $("garden-setup-location").addEventListener("change", () => { if (!state.settings?.values?.garden_home) $("garden-setup-home").value = $("garden-setup-location").value.trim() + "/Home.md"; });
  }
  document.querySelectorAll("[data-consolidation-choice]").forEach(button => {
    button.addEventListener("click", () => chooseConsolidation(button.dataset.consolidationChoice));
  });
  $("consolidation-return").addEventListener("click", event => openConsolidationReview(event.currentTarget));
  for (const action of ["preview", "apply"]) $("consolidation-" + action).addEventListener("click", () => reviewConsolidation(action));
  for (const id of ["destination", "quiesced"]) $("consolidation-" + id).addEventListener("input", resetConsolidationPreview);
  for (const id of ["close", "done"]) $("consolidation-" + id).addEventListener("click", () => $("consolidation-dialog").close());
  $("consolidation-dialog").addEventListener("cancel", event => {
    if (state.consolidationBusy || (!$("consolidation-prompt").hidden && !state.locationRestart)) {
      event.preventDefault();
      if (!state.consolidationBusy) chooseConsolidation("later");
    }
  });
  $("consolidation-dialog").addEventListener("close", () => {
    const trigger = state.consolidationReturnFocus;
    if (trigger?.getClientRects().length) trigger.focus();
    else $("settings-toggle").focus();
    state.consolidationReturnFocus = null;
  });
  for (const action of ["preview", "apply", "recover", "rollback", "check", "repair-preview", "cleanup-preview"]) $(`organization-${action}`).addEventListener("click", () => organizationAction(action));
  for (const id of ["organization-operation", "organization-source-vault", "organization-source-roots", "organization-destination", "organization-remap", "organization-quiesced"]) $(id).addEventListener("input", () => { state.organizationPlan = null; $("organization-apply").disabled = true; });
  $("organization-operation").addEventListener("change", () => { if ($("organization-operation").value === "library_consolidation") $("organization-destination").value = "LLM Wiki"; });
  $("isolation-preview").addEventListener("click", () => runtimeAction("preview"));
  $("isolation-run").addEventListener("click", () => runtimeAction("apply"));
  $("connection-retry").addEventListener("click", refresh);
  $("proposal-preview-button").addEventListener("click", () => openProposalPreview());
  refresh();
  setInterval(refresh, 5000);
  setInterval(() => {
    if (state.snapshot?.runs?.active?.length) renderLayers();
  }, 1000);
})();
