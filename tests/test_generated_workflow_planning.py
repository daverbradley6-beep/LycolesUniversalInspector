"""Evidence-bounded generated-control workflow planning tests."""
import copy
import importlib.util
import pathlib
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]

def load(name,filename):
    spec=importlib.util.spec_from_file_location(name,ROOT/"tools"/filename)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

discovery=load("workflow_action_discovery","discover_action_capabilities.py")
planner=load("generated_workflow_planner","plan_generated_workflows.py")
generator=load("generated_workflow_generator","generate_guided_workflow.py")

def identity(button):
    return [{"name":"PlayerGui","className":"PlayerGui","ordinal":1},
        {"name":"HUD","className":"ScreenGui","ordinal":1},
        {"name":"Shop","className":"Frame","ordinal":1},
        {"name":button,"className":"TextButton","ordinal":1}]

def event(button,sequence,before,after,transaction="shop-flow"):
    return {"path":"PlayerGui.HUD.Shop."+button,"pathIdentity":identity(button),
        "controlType":"GuiButton.Activated","featureCandidate":"shops",
        "transactionId":transaction,"sequence":sequence,
        "controlMetadata":{"controlClass":"TextButton","text":button,
            "visible":True,"active":True,"selectable":True,"autoButtonColor":True,
            "interactable":True,"ancestorVisible":True,"screenEnabled":True,
            "withinScrollingBounds":True,"effectiveVisible":True},
        "stateChanges":[{"key":"Data.ShopStage","before":before,"after":after,
            "stateIdentityStatus":"component-resolved","stateIdentity":[
                {"name":"Data","className":"Folder","ordinal":1},
                {"name":"ShopStage","className":"IntValue","ordinal":1}]}]}

def plan():
    return {"integrity":{"scanComplete":True,"placeId":789,"scanId":"workflow-scan"},
        "requestedCapability":"Complete the observed shop flow","features":[],
        "actionableObjects":[],"observedInteractionHistory":[
            event("Select",1,2,3),event("Confirm",2,3,4)]}


def state_change(before,after):
    return [{"key":"Data.ShopStage","before":before,"after":after,
        "stateIdentityStatus":"component-resolved","stateIdentity":[
            {"name":"Data","className":"Folder","ordinal":1},
            {"name":"ShopStage","className":"IntValue","ordinal":1}]}]



def gui_transition_event(button,sequence,transaction="gui-review-flow"):
    return {"path":"PlayerGui.HUD.Shop."+button,
        "pathIdentity":identity(button),"controlType":"GuiButton.Activated",
        "featureCandidate":"training","transactionId":transaction,"sequence":sequence,
        "controlMetadata":{"controlClass":"TextButton","text":button,
            "visible":True,"active":True,"selectable":True,"autoButtonColor":True,
            "interactable":True,"ancestorVisible":True,"screenEnabled":True,
            "withinScrollingBounds":True,"effectiveVisible":True},
        "stateChanges":[],"guiStateChanges":[{"path":"PlayerGui.HUD.Shop.Panel",
            "beforeVisible":False,"afterVisible":True}]}



def tool_event(sequence,before,after,transaction="mixed-flow"):
    return {"path":"LocalPlayer.Backpack.Sword","pathIdentity":[
            {"name":"LocalPlayer","className":"Player","ordinal":1},
            {"name":"Backpack","className":"Backpack","ordinal":1},
            {"name":"Sword","className":"Tool","ordinal":1}],
        "controlType":"Tool.Activated","featureCandidate":"combat",
        "transactionId":transaction,"sequence":sequence,
        "controlMetadata":{"tooltip":"Train","requiresHandle":True,"canBeDropped":False,
            "enabled":True,"manualActivationOnly":False},
        "stateChanges":state_change(before,after)}


def prompt_event(sequence,before,after,transaction="mixed-flow"):
    return {"path":"Workspace.Shop.Door.Prompt","pathIdentity":[
            {"name":"Workspace","className":"Workspace","ordinal":1},
            {"name":"Shop","className":"Model","ordinal":1},
            {"name":"Door","className":"Part","ordinal":1},
            {"name":"Prompt","className":"ProximityPrompt","ordinal":1}],
        "controlType":"ProximityPrompt.Triggered","featureCandidate":"shops",
        "transactionId":transaction,"sequence":sequence,
        "controlMetadata":{"actionText":"Open","objectText":"Shop Door","enabled":True,
            "holdDuration":0,"maxActivationDistance":10,"keyboardKeyCode":"E",
            "gamepadKeyCode":"ButtonX","anchorPath":"Workspace.Shop.Door",
            "anchorPosition":{"x":1,"y":2,"z":3}},
        "stateChanges":state_change(before,after)}


class GeneratedWorkflowPlanningTests(unittest.TestCase):
    def analyze(self,value):
        actions=discovery.analyze(value)
        return planner.plan(value,actions)

    def test_explicitly_linked_generated_controls_form_reviewable_candidate(self):
        result=self.analyze(plan())
        self.assertEqual(result["schemaVersion"],"114.generated-workflow-plan.1")
        self.assertEqual(result["summary"]["workflowCandidates"],1)
        candidate=result["workflowCandidates"][0]
        self.assertEqual([step["targetLabel"] for step in candidate["steps"]],
            ["Select","Confirm"])
        self.assertTrue(candidate["exactOrderObserved"])
        self.assertTrue(candidate["allStepsGenerationReady"])
        self.assertTrue(candidate["manualGuiActivationRequired"])
        self.assertTrue(candidate["guidedTrialGenerationReady"])
        self.assertEqual(result["summary"]["guidedTrialGenerationReadyWorkflows"],1)
        self.assertEqual(candidate["stateContinuityLinks"],[{"fromStep":1,"toStep":2,
            "stateKey":"Data.ShopStage","value":3,
            "classification":"observed-state-continuity","causalityProven":False}])
        self.assertEqual(candidate["steps"][1]["entryStatePrerequisite"],{
            "key":"Data.ShopStage","value":3,"stateIdentity":[
                {"name":"Data","className":"Folder","ordinal":1},
                {"name":"ShopStage","className":"IntValue","ordinal":1}],
            "classification":"exact-observed-entry-state","causalityProven":False})
        self.assertFalse(candidate["automaticallyExecutable"])
        self.assertTrue(candidate["executionReady"])
        self.assertEqual(candidate["executionMode"],"mixed-guided")
        cadence=candidate["inputCadenceSignals"]
        self.assertEqual(cadence["strongestCadence"],"single")
        self.assertIn("gui-activate",cadence["actionKinds"])
        self.assertFalse(cadence["causalityProven"])
        self.assertFalse(result["claims"]["causalityProven"])
        self.assertEqual(result["summary"]["executionReadyWorkflows"],1)
        self.assertEqual(result["summary"]["workflowsWithBurstCadenceSignals"],0)
        self.assertTrue(all(step["observationBaseline"]=={
            "timing":"unknown","preActivationBaselineAvailable":False,
            "possibleSynchronousLoss":True} for step in candidate["steps"]))
        forged=copy.deepcopy(result)
        forged["workflowCandidates"][0]["steps"][0]["observationBaseline"][
            "possibleSynchronousLoss"]=False
        with self.assertRaisesRegex(ValueError,"step contract"):
            generator.validate(forged)


    def test_workflow_baseline_accepts_legacy_input_event_callback(self):
        value=plan();first,second=value["observedInteractionHistory"]
        first.update(baselineSource="input-event-callback",
            baselineTiming="activation-callback",preActivationBaselineAvailable=False)
        second.update(baselineSource="GuiButton.InputBegan",baselineTiming="pre-activation",
            preActivationBaselineAvailable=True,baselineAgeSeconds=0.02)
        result=self.analyze(value)
        candidate=result["workflowCandidates"][0]
        self.assertEqual(candidate["steps"][0]["observationBaseline"]["timing"],
            "activation-callback")
        self.assertTrue(candidate["steps"][0]["observationBaseline"]["possibleSynchronousLoss"])
        self.assertEqual(candidate["steps"][1]["observationBaseline"]["timing"],
            "pre-activation")

    def test_workflow_cadence_signals_capture_burst_sequences(self):
        value=plan()
        value["observedInteractionHistory"].append(event("Finalize",3,4,5))
        for item in value["observedInteractionHistory"]:
            item["workflow"]={"action":"reload"}
        result=self.analyze(value)
        candidate=result["workflowCandidates"][0]
        cadence=candidate["inputCadenceSignals"]
        self.assertEqual(cadence["strongestCadence"],"burst")
        self.assertIn("reload",cadence["actionKinds"])
        self.assertEqual(result["summary"]["workflowsWithBurstCadenceSignals"],1)
        self.assertEqual(result["summary"]["workflowsWithSustainedCadenceSignals"],0)


    def test_workflow_automatic_action_signals_propagate_from_discovery(self):
        value=plan()
        value["observedInteractionHistory"].append(event("Finalize",3,4,5))
        for item in value["observedInteractionHistory"]:
            item["inferredAction"]={"kind":"fire","source":"input-observed"}
        result=self.analyze(value)
        candidate=result["workflowCandidates"][0]
        automatic=candidate["automaticActionSignals"]
        self.assertTrue(automatic["containsAutomaticCandidate"])
        self.assertGreaterEqual(automatic["automaticCandidateCount"],1)
        self.assertIn("fire",automatic["actionKinds"])
        matched=automatic["matchedInferences"]
        self.assertGreaterEqual(len(matched),1)
        self.assertEqual(matched[0]["actionKind"],"fire")
        self.assertTrue(matched[0]["automaticActionCandidate"])
        self.assertEqual(result["summary"]["workflowsWithAutomaticActionCandidates"],1)

    def test_explicit_user_recording_establishes_order_without_causality(self):
        value=plan();transaction="user-recorded-12345678"
        for order,item in enumerate(value["observedInteractionHistory"],1):
            item.update(transactionId=transaction,transactionOrder=order,
                transactionLinkSource="explicit-user-armed-recording",sessionId="session",
                sessionElapsedSeconds=10.0+order,
                explicitWorkflowRecording={"recordingId":transaction,"order":order,
                    "startedElapsedSeconds":10.0,"maxDurationSeconds":60,"maxEvents":8,
                    "linkageSource":"explicit-user-armed-recording","explicitUserArmed":True,
                    "establishesOrdering":True,"causalityProven":False,
                    "runtimeVerified":False,"gameplayVerified":False})
        result=self.analyze(value);candidate=result["workflowCandidates"][0]
        self.assertEqual(result["summary"]["explicitRecordingTransactions"],1)
        self.assertEqual(candidate["linkageSource"],"explicit-user-armed-recording")
        self.assertTrue(candidate["exactOrderObserved"])
        self.assertFalse(candidate["causalityProven"])
        forged_plan=copy.deepcopy(result)
        forged_plan["workflowCandidates"][0]["linkageSource"]="observed-shared-transaction"
        with self.assertRaisesRegex(ValueError,"linkage source"):
            generator.validate(forged_plan)
        forged=copy.deepcopy(value)
        forged["observedInteractionHistory"][1]["transactionOrder"]=1
        with self.assertRaisesRegex(ValueError,"explicit workflow recording"):
            self.analyze(forged)
        cross_session=copy.deepcopy(value)
        cross_session["observedInteractionHistory"][1]["sessionId"]="other"
        with self.assertRaisesRegex(ValueError,"explicit workflow recording"):
            self.analyze(cross_session)
        expired=copy.deepcopy(value)
        expired["observedInteractionHistory"][1]["sessionElapsedSeconds"]=70.001
        with self.assertRaisesRegex(ValueError,"explicit workflow recording"):
            self.analyze(expired)

    def test_automatic_activity_window_recording_is_not_explicit_user_recording(self):
        transaction="auto-recorded-1234"
        events=[
            {"transactionId":transaction,"sequence":1,
             "transactionLinkSource":"automatic-activity-window",
             "sessionId":"session","sessionElapsedSeconds":2.723,
             "explicitWorkflowRecording":{
                 "recordingId":transaction,"order":1,"startedElapsedSeconds":2.723,
                 "maxDurationSeconds":60,"maxEvents":8,
                 "linkageSource":"automatic-activity-window",
                 "explicitUserArmed":False,"establishesOrdering":True,
                 "causalityProven":False,"runtimeVerified":False,"gameplayVerified":False}},
            {"transactionId":transaction,"sequence":2,
             "transactionLinkSource":"automatic-activity-window",
             "sessionId":"session","sessionElapsedSeconds":3.119,
             "explicitWorkflowRecording":{
                 "recordingId":transaction,"order":2,"startedElapsedSeconds":2.723,
                 "maxDurationSeconds":60,"maxEvents":8,
                 "linkageSource":"automatic-activity-window",
                 "explicitUserArmed":False,"establishesOrdering":True,
                 "causalityProven":False,"runtimeVerified":False,"gameplayVerified":False}}
        ]
        self.assertFalse(planner._explicit_recording(events,transaction))


    def test_session_timing_is_review_only_and_does_not_create_linkage(self):
        value=plan();first,second=value["observedInteractionHistory"]
        first.update(transactionId="event-one",sessionId="session",sessionElapsedSeconds=20.0)
        second.update(transactionId="event-two",sessionId="session",sessionElapsedSeconds=23.125)
        result=self.analyze(value);adjacency=result["temporalAdjacency"]
        self.assertEqual(result["summary"]["planningStatus"],"execution-ready-candidates")
        self.assertEqual(result["summary"]["workflowCandidates"],2)
        self.assertEqual(result["summary"]["singleStepExecutionReadyWorkflows"],2)
        self.assertTrue(all(item["stepCount"]==1 and item["executionReady"]
            for item in result["workflowCandidates"]))
        self.assertEqual(adjacency["unlinkedAdjacentPairs"],1)
        self.assertEqual(adjacency["candidates"][0]["gapSeconds"],3.125)
        self.assertFalse(adjacency["usedForWorkflowLinkage"])
        self.assertFalse(adjacency["candidates"][0]["causalityProven"])
        second["sessionElapsedSeconds"]=float("inf")
        with self.assertRaisesRegex(ValueError,"session timing"):
            self.analyze(value)

    def test_gui_reveal_descendant_followup_is_review_only(self):
        value=plan();source,target=value["observedInteractionHistory"]
        source.update(transactionId="event-one",sessionId="session",sessionElapsedSeconds=20.0,
            guiStateChanges=[{"path":"PlayerGui.HUD.Shop.Confirm",
                "pathIdentity":identity("Confirm"),"beforeVisible":False,"afterVisible":True}])
        target.update(transactionId="event-two",sessionId="session",sessionElapsedSeconds=22.5,
            guiRevealFollowup={"sourceSequence":1,
                "sourcePath":"PlayerGui.HUD.Shop.Select","sourcePathIdentity":identity("Select"),
                "revealedPath":"PlayerGui.HUD.Shop.Confirm",
                "revealedPathIdentity":identity("Confirm"),"sourceObservationWindowSeconds":0.35,
                "elapsedSinceSourceSeconds":2.5,
                "classification":"observed-gui-reveal-descendant-followup",
                "explicitlyLinked":False,"temporalCorrelationOnly":True,
                "causalityProven":False,"runtimeVerified":False,"gameplayVerified":False})
        result=self.analyze(value);followups=result["guiRevealFollowups"]
        self.assertEqual(result["summary"]["planningStatus"],"execution-ready-candidates")
        self.assertEqual(result["summary"]["workflowCandidates"],2)
        self.assertEqual(result["summary"]["singleStepExecutionReadyWorkflows"],2)
        self.assertEqual(result["summary"]["guiRevealFollowupCandidates"],1)
        self.assertEqual(followups["candidateCount"],1)
        self.assertEqual(followups["candidates"][0]["targetSequence"],2)
        self.assertFalse(followups["usedForWorkflowLinkage"])
        self.assertFalse(followups["candidates"][0]["causalityProven"])
        forged=copy.deepcopy(value)
        forged["observedInteractionHistory"][1]["guiRevealFollowup"]["causalityProven"]=True
        with self.assertRaisesRegex(ValueError,"GUI reveal followup"):
            self.analyze(forged)
        cross_session=copy.deepcopy(value)
        cross_session["observedInteractionHistory"][1]["sessionId"]="other-session"
        with self.assertRaisesRegex(ValueError,"GUI reveal followup"):
            self.analyze(cross_session)
        expired=copy.deepcopy(value)
        expired["observedInteractionHistory"][1]["sessionElapsedSeconds"]=36.0
        expired["observedInteractionHistory"][1]["guiRevealFollowup"]["elapsedSinceSourceSeconds"]=16.0
        with self.assertRaisesRegex(ValueError,"GUI reveal followup"):
            self.analyze(expired)

    def test_gui_reveal_requires_observed_transition_and_identity_containment(self):
        value=plan();source,target=value["observedInteractionHistory"]
        source.update(transactionId="event-one",sessionId="session",sessionElapsedSeconds=20.0,
            guiStateChanges=[])
        target.update(transactionId="event-two",sessionId="session",sessionElapsedSeconds=21.0,
            guiRevealFollowup={"sourceSequence":1,
                "sourcePath":"PlayerGui.HUD.Shop.Select","sourcePathIdentity":identity("Select"),
                "revealedPath":"PlayerGui.HUD.Shop.Other","revealedPathIdentity":identity("Other"),
                "sourceObservationWindowSeconds":0.35,"elapsedSinceSourceSeconds":1.0,
                "classification":"observed-gui-reveal-descendant-followup",
                "explicitlyLinked":False,"temporalCorrelationOnly":True,
                "causalityProven":False,"runtimeVerified":False,"gameplayVerified":False})
        with self.assertRaisesRegex(ValueError,"GUI reveal followup"):
            self.analyze(value)




    def test_request_alignment_ranks_executable_workflows_before_lexical_order(self):
        value=plan();value["requestedCapability"]="Train with the sword in combat"
        value["observedInteractionHistory"]=[
            event("Select",1,0,1,"a-shop"),event("Confirm",2,1,2,"a-shop"),
            tool_event(3,2,3,"z-combat"),tool_event(4,3,4,"z-combat")]
        result=self.analyze(value);candidates=result["workflowCandidates"]
        self.assertEqual(len(candidates),2)
        self.assertEqual(candidates[0]["transactionId"],"z-combat")
        self.assertEqual(candidates[0]["selection"]["matchedTerms"],["combat","sword"])
        self.assertGreater(candidates[0]["selection"]["requestScore"],
            candidates[1]["selection"]["requestScore"])
        self.assertEqual(result["summary"]["requestAlignedWorkflows"],1)
        self.assertEqual(result["summary"]["selectedExecutionCandidateId"],candidates[0]["id"])


    def test_request_alignment_normalizes_gerund_action_words(self):
        value=plan();value["requestedCapability"]="Automate training"
        value["observedInteractionHistory"]=[tool_event(1,0,1,"train-flow"),
            tool_event(2,1,2,"train-flow")]
        for item in value["observedInteractionHistory"]:
            item["workflow"]={"phase":"initiated","action":"train",
                "confidence":"bounded-name-context-heuristic","verified":False}
        result=self.analyze(value);candidate=result["workflowCandidates"][0]
        self.assertEqual(candidate["transactionId"],"train-flow")
        self.assertTrue(candidate["selection"]["requestAligned"])
        self.assertIn("train",candidate["selection"]["matchedTerms"])
        self.assertGreaterEqual(candidate["selection"]["requestScore"],4)
        self.assertEqual(result["summary"]["requestAlignedWorkflows"],1)


    def test_gerund_label_alignment_stays_validator_compatible(self):
        value=plan();value["requestedCapability"]="Automate training"
        value["observedInteractionHistory"]=[
            event("Training",1,0,1,"train-label-flow"),
            event("Continue",2,1,2,"train-label-flow")]
        for item in value["observedInteractionHistory"]:
            item["featureCandidate"]=None
        result=self.analyze(value);candidate=result["workflowCandidates"][0]
        self.assertTrue(candidate["selection"]["requestAligned"])
        self.assertEqual(candidate["selection"]["matchedTerms"],["train"])
        self.assertEqual(candidate["selection"]["requestedTerms"],["train"])
        self.assertNotIn("traine",candidate["selection"]["requestedTerms"])
        self.assertEqual(len(generator.validate(result)),1)


    def test_malformed_requested_capability_fails_closed(self):
        value=plan();value["requestedCapability"]="x"*1001
        with self.assertRaisesRegex(ValueError,"requested capability"):
            self.analyze(value)

    def test_unlinked_or_partially_ready_events_do_not_form_workflow(self):
        value=plan()
        for item in value["observedInteractionHistory"]:item.pop("transactionId")
        result=self.analyze(value)
        self.assertEqual(result["workflowCandidates"],[])
        self.assertEqual(result["summary"]["planningStatus"],"no-explicit-linkage")
        self.assertEqual(result["summary"]["unlinkedEvents"],2)
        value=plan();value["observedInteractionHistory"][1]["controlMetadata"]["visible"]=False
        value["observedInteractionHistory"][1]["controlMetadata"]["effectiveVisible"]=False
        result=self.analyze(value)
        self.assertEqual(result["workflowCandidates"],[])
        self.assertEqual(result["summary"]["planningStatus"],
            "no-multi-step-generation-ready-contract")
        self.assertEqual(result["summary"]["transactionsWithInsufficientGenerationReadySteps"],1)

    def test_linked_gui_transition_only_events_surface_review_only_candidate(self):
        value=plan();value["requestedCapability"]="Open training panel"
        value["observedInteractionHistory"]= [
            gui_transition_event("Open Training",1),
            gui_transition_event("Confirm Training",2)]
        result=self.analyze(value);summary=result["summary"]
        self.assertEqual(summary["planningStatus"],"review-only-candidates")
        self.assertEqual(summary["workflowCandidates"],1)
        self.assertEqual(summary["reviewOnlyLinkedCandidates"],1)
        self.assertEqual(summary["requestAlignedReviewOnlyLinkedCandidates"],1)
        candidate=result["workflowCandidates"][0]
        self.assertEqual(summary["selectedReviewOnlyCandidateId"],candidate["id"])
        self.assertFalse(candidate["executionReady"])
        self.assertFalse(candidate["guidedTrialGenerationReady"])
        self.assertEqual(candidate["executionMode"],"review-only")
        self.assertEqual(candidate["reviewEvidenceType"],"linked-gui-transition-only")
        self.assertTrue(candidate["reviewOnlyScalarContractMissing"])
        self.assertTrue(candidate["selection"]["requestAligned"])
        self.assertIn("train",candidate["selection"]["matchedTerms"])
        self.assertEqual(generator.validate(result),[])

    def test_unique_per_event_transaction_ids_are_not_reported_as_linked(self):
        value=plan();events=value["observedInteractionHistory"]
        events[0]["transactionId"]="event-1";events[1]["transactionId"]="event-2"
        result=self.analyze(value);summary=result["summary"]
        self.assertEqual(len(result["workflowCandidates"]),2)
        self.assertTrue(all(item["stepCount"]==1 for item in result["workflowCandidates"]))
        self.assertEqual(summary["transactionGroups"],2)
        self.assertEqual(summary["singletonTransactions"],2)
        self.assertEqual(summary["multiEventTransactions"],0)
        self.assertEqual(summary["linkedTransactions"],0)
        self.assertEqual(summary["singleStepExecutionReadyWorkflows"],2)
        self.assertEqual(summary["planningStatus"],"execution-ready-candidates")


    def test_singleton_tool_transaction_forms_execution_ready_automatic_candidate(self):
        value=plan();value["observedInteractionHistory"]= [tool_event(1,0,1,"single-tool")]
        result=self.analyze(value);summary=result["summary"]
        self.assertEqual(summary["planningStatus"],"execution-ready-candidates")
        self.assertEqual(summary["workflowCandidates"],1)
        self.assertEqual(summary["singleStepExecutionReadyWorkflows"],1)
        candidate=result["workflowCandidates"][0]
        self.assertEqual(candidate["stepCount"],1)
        self.assertTrue(candidate["executionReady"])
        self.assertTrue(candidate["guidedTrialGenerationReady"])
        self.assertTrue(candidate["automaticallyExecutable"])
        self.assertEqual(candidate["executionMode"],"bounded-automatic")
        self.assertIn("Single-step workflow captures one bounded action attempt only",
            candidate["blockers"])
        self.assertEqual(len(generator.validate(result)),1)

    def test_duplicate_sequence_and_forged_claim_fail_closed(self):
        value=plan();value["observedInteractionHistory"][1]["sequence"]=1
        actions=discovery.analyze(value)
        with self.assertRaisesRegex(ValueError,"Duplicate sequence"):
            planner.plan(value,actions)
        value=plan();actions=discovery.analyze(value);actions["claims"]["causalityProven"]=True
        with self.assertRaisesRegex(ValueError,"claims mismatch"):
            planner.plan(value,actions)


    def test_mixed_gui_tool_prompt_workflow_is_generation_ready(self):
        value=plan();value["observedInteractionHistory"]=[
            event("Select",1,0,1,"mixed-flow"),tool_event(2,1,2),prompt_event(3,2,3)]
        result=self.analyze(value);candidate=result["workflowCandidates"][0]
        self.assertEqual([step["kind"] for step in candidate["steps"]],[
            "guided-gui-activation-trial","official-tool-activation-trial",
            "proximity-prompt-trial"])
        self.assertTrue(candidate["guidedTrialGenerationReady"])
        self.assertEqual(candidate["executionMode"],"mixed-guided")
        self.assertTrue(candidate["executionReady"])
        self.assertFalse(candidate["automaticallyExecutable"])
        self.assertEqual(result["summary"]["executionReadyWorkflows"],1)


    def test_mixed_prompt_gui_workflow_without_prompt_anchor_metadata_is_generation_ready(self):
        value=plan();value["observedInteractionHistory"]=[
            prompt_event(1,0,1,"prompt-gui-no-anchor"),event("Confirm",2,1,2,"prompt-gui-no-anchor")]
        value["observedInteractionHistory"][0]["controlMetadata"].pop("anchorPath",None)
        value["observedInteractionHistory"][0]["controlMetadata"].pop("anchorPosition",None)
        result=self.analyze(value)
        candidate=result["workflowCandidates"][0]
        self.assertTrue(candidate["guidedTrialGenerationReady"])
        self.assertTrue(candidate["executionReady"])
        self.assertEqual(candidate["executionMode"],"mixed-guided")
        self.assertEqual([step["kind"] for step in candidate["steps"]],[
            "proximity-prompt-trial","guided-gui-activation-trial"])
        self.assertEqual(result["summary"]["executionReadyWorkflows"],1)


    def test_mixed_prompt_gui_workflow_without_prompt_state_identity_stays_generation_ready(self):
        value=plan();value["observedInteractionHistory"]=[
            prompt_event(1,0,1,"prompt-gui-no-state-identity"),
            event("Confirm",2,1,2,"prompt-gui-no-state-identity")]
        prompt_change=value["observedInteractionHistory"][0]["stateChanges"][0]
        prompt_change.pop("stateIdentityStatus",None)
        prompt_change.pop("stateIdentity",None)
        result=self.analyze(value)
        candidate=result["workflowCandidates"][0]
        self.assertTrue(candidate["guidedTrialGenerationReady"])
        self.assertTrue(candidate["executionReady"])
        self.assertEqual([step["kind"] for step in candidate["steps"]],[
            "proximity-prompt-trial","guided-gui-activation-trial"])
        self.assertEqual(result["summary"]["executionReadyWorkflows"],1)

    def test_tool_prompt_workflow_is_bounded_automatic_candidate(self):
        value=plan();value["observedInteractionHistory"]=[
            tool_event(1,0,1,"automatic-flow"),prompt_event(2,1,2,"automatic-flow")]
        candidate=self.analyze(value)["workflowCandidates"][0]
        self.assertTrue(candidate["guidedTrialGenerationReady"])
        self.assertEqual(candidate["executionMode"],"bounded-automatic")
        self.assertTrue(candidate["executionReady"])
        self.assertTrue(candidate["automaticallyExecutable"])
        self.assertFalse(candidate["runtimeVerified"])
        self.assertFalse(candidate["gameplayVerified"])

    def test_long_repeated_action_sequence_is_generation_ready(self):
        value=plan();value["observedInteractionHistory"]=[
            (tool_event if sequence%2 else prompt_event)(sequence,sequence-1,sequence,"long-flow")
            for sequence in range(1,25)]
        result=self.analyze(value);candidate=result["workflowCandidates"][0]
        self.assertEqual(candidate["stepCount"],24)
        self.assertEqual([step["kind"] for step in candidate["steps"][:4]],[
            "official-tool-activation-trial","proximity-prompt-trial",
            "official-tool-activation-trial","proximity-prompt-trial"])
        self.assertTrue(candidate["executionReady"])
        self.assertEqual(len(generator.validate(result)[0]["steps"]),24)

    def test_sequence_over_sixty_four_steps_stays_review_only(self):
        value=plan();value["observedInteractionHistory"]=[
            tool_event(sequence,sequence-1,sequence,"over-bound") for sequence in range(1,66)]
        result=self.analyze(value);candidate=result["workflowCandidates"][0]
        self.assertEqual(candidate["stepCount"],65)
        self.assertFalse(candidate["executionReady"])
        self.assertEqual(candidate["executionMode"],"review-only")
        self.assertIn("Workflow exceeds the bounded 64-step generation limit",candidate["blockers"])
        self.assertEqual(generator.validate(result),[])


    def test_exact_determinism(self):
        value=plan();actions=discovery.analyze(value)
        self.assertEqual(planner.plan(value,actions),planner.plan(copy.deepcopy(value),copy.deepcopy(actions)))

    def test_legacy_flat_paths_remain_single_control_compatible_but_not_workflow_ready(self):
        value=plan();actions=discovery.analyze(value)
        for target in actions["guiInteractions"]["targets"]:
            target["identityMode"]="legacy-flat-path";target["pathIdentity"]=None
            target["selectedOutcome"]["stateIdentity"]=None
        result=planner.plan(value,actions)
        self.assertEqual(result["workflowCandidates"],[])
        self.assertEqual(result["summary"]["executionReadyWorkflows"],0)

    def test_unmapped_intermediate_event_is_disclosed_and_breaks_continuity(self):
        value=plan();value["observedInteractionHistory"][1]["sequence"]=3
        value["observedInteractionHistory"].insert(1,{"transactionId":"shop-flow","sequence":2,
            "path":"PlayerGui.HUD.Shop.Unknown","controlType":"GuiButton.Activated"})
        candidate=self.analyze(value)["workflowCandidates"][0]
        self.assertFalse(candidate["allStepsGenerationReady"])
        self.assertFalse(candidate["guidedTrialGenerationReady"])
        self.assertEqual(candidate["unmappedLinkedEvents"],1)
        self.assertEqual([step["transactionOrder"] for step in candidate["steps"]],[1,3])
        self.assertEqual(candidate["stateContinuityLinks"],[])
        self.assertIn("One or more linked events lack exact generation-ready contracts",
            candidate["blockers"])

    def test_text_only_gui_metadata_drift_can_still_plan_guided_workflow(self):
        value={"integrity":{"scanComplete":True,"placeId":789,"scanId":"workflow-scan"},
            "requestedCapability":"Complete the observed shop flow","features":[],
            "actionableObjects":[],"observedInteractionHistory":[
                event("Select",1,2,3),event("Select",2,3,4)]}
        value["observedInteractionHistory"][1]["controlMetadata"]["text"]="Select Tier 2"
        result=self.analyze(value)
        self.assertEqual(result["summary"]["workflowCandidates"],1)
        candidate=result["workflowCandidates"][0]
        self.assertTrue(candidate["guidedTrialGenerationReady"])
        self.assertEqual([step["targetPath"] for step in candidate["steps"]],[
            "PlayerGui.HUD.Shop.Select","PlayerGui.HUD.Shop.Select"])

    def test_forged_step_snapshot_or_identity_fails_closed(self):
        value=plan();actions=discovery.analyze(value)
        actions["guiInteractions"]["targets"][0]["guiMetadata"]["text"]="Forged"
        with self.assertRaisesRegex(ValueError,"step evidence drift"):
            planner.plan(value,actions)
        actions=discovery.analyze(value)
        actions["guiInteractions"]["targets"][0]["pathIdentity"][-1]["ordinal"]=2
        with self.assertRaisesRegex(ValueError,"step evidence drift"):
            planner.plan(value,actions)

if __name__=="__main__":unittest.main()
