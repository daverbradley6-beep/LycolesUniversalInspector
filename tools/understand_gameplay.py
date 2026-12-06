#!/usr/bin/env python3
"""Derive composable gameplay candidates from validated client-visible evidence.

The output describes structural candidates and temporal correlations. It never
turns names, state transitions, or request text into causal or executable claims.
"""
import argparse
import hashlib
import json
import pathlib
import re
import sys

SCHEMA_VERSION="110.gameplay-understanding.2"
MAX_FEATURES=5000
MAX_SYSTEMS=128
MAX_EVENTS=2000
MAX_CHANGES=32
MAX_TEXT=240
SCALARS=(str,int,float,bool)

DEFAULT_FEATURE_SYSTEMS={
    "pets":("companion_collection","Companions and collectible entities"),
    "shops":("commerce","Purchasing and exchange"),
    "upgrades":("commerce","Purchasing and exchange"),
    "travel":("navigation","World traversal and area access"),
    "ui_navigation":("navigation","World traversal and area access"),
    "quests":("task_progression","Tasks and objective progression"),
    "rewards":("reward_collection","Repeatable and milestone rewards"),
    "combat":("combat","Combat and opponent interaction"),
    "inventory":("item_management","Inventory and equipment"),
    "training":("resource_progression","Repeatable stat or resource progression"),
    "progression":("resource_progression","Repeatable stat or resource progression"),
    "rebirth":("prestige_progression","Reset-based progression"),
    "bosses":("boss_encounters","Boss or arena encounters"),
    "crafting":("crafting","Item transformation and upgrades"),
}
DEFAULT_SYSTEM_ALIASES={
    "companion_collection":{"pet","pets","egg","eggs","hatch","companion"},
    "commerce":{"shop","shops","buy","purchase","sell","upgrade","currency"},
    "navigation":{"travel","teleport","portal","world","area","move","ui","menu","panel","screen","tab"},
    "task_progression":{"quest","quests","mission","objective","task"},
    "reward_collection":{"reward","rewards","claim","chest","gift","daily"},
    "combat":{"combat","attack","aim","weapon","enemy","player","esp","target"},
    "item_management":{"inventory","item","items","equip","equipment","loadout"},
    "resource_progression":{"farm","auto","blow","bubble","bubbles","train","resource","capacity"},
    "prestige_progression":{"rebirth","prestige","ascend","reset"},
    "boss_encounters":{"boss","raid","arena"},
    "crafting":{"craft","fuse","forge","enchant","evolve"},
}
DEFAULT_ACTION_ROLES={
    "blow":"generate_resource","train":"generate_resource","collect":"collect_resource",
    "sell":"convert_resource","convert":"convert_resource","exchange":"convert_resource",
    "hatch":"acquire_item","open":"acquire_item","purchase":"spend_resource",
    "buy":"spend_resource","upgrade":"spend_resource","claim":"collect_reward",
    "equip":"manage_loadout","unequip":"manage_loadout","unequip-all":"manage_loadout",
    "craft":"transform_item","fuse":"transform_item","rebirth":"prestige",
    "travel":"navigate","teleport":"navigate","attack":"combat_action",
    "shoot":"combat_action","fire":"combat_action","aim":"combat_utility",
}
DEFAULT_ACTION_ALIASES={
    "hatch":{"hatch","egg","eggs"},"blow":{"blow","bubble","bubbles"},
    "sell":{"sell","selling"},"purchase":{"buy","purchase","shop"},
    "upgrade":{"upgrade","improve"},"claim":{"claim","reward"},
    "travel":{"travel","teleport","navigate"},"attack":{"attack","combat"},
    "aim":{"aim","aimbot","target"},"equip":{"equip","loadout"},
}
DEFAULT_ACTION_BLOCKERS={
    "hatch":["selected_target_identity","interaction_mechanism","mode_semantics",
             "navigation_contract","resource_requirement","observable_result","failure_outcomes"],
    "blow":["interaction_mechanism","capacity_state","observable_result","failure_outcomes"],
    "sell":["interaction_mechanism","capacity_state","sell_location","observable_result","failure_outcomes"],
    "purchase":["selected_target_identity","interaction_mechanism","resource_requirement","failure_outcomes"],
    "upgrade":["selected_target_identity","interaction_mechanism","resource_requirement","failure_outcomes"],
    "travel":["selected_target_identity","navigation_contract","arrival_observation","failure_outcomes"],
    "attack":["target_identity","interaction_mechanism","game_restrictions","failure_outcomes"],
    "aim":["target_identity","camera_contract","visibility_constraints","game_restrictions"],
}
DEFAULT_TIER_ORDER={
    "structural_candidate":0,"interaction_observed":1,"temporal_state_correlation":2,
    "observable_outcome_candidate_unverified":3,
}

CLASSIFICATION_RULES_PATH=pathlib.Path(__file__).resolve().with_name("gameplay_classification_rules.json")
CLASSIFICATION_RULES_SCHEMA_VERSION="110.classification-rules.1"
CLASSIFICATION_RULES_VERSION="builtin-default"
FEATURE_SYSTEMS=dict(DEFAULT_FEATURE_SYSTEMS)
SYSTEM_ALIASES={key:set(value) for key,value in DEFAULT_SYSTEM_ALIASES.items()}
ACTION_ROLES=dict(DEFAULT_ACTION_ROLES)
ACTION_ALIASES={key:set(value) for key,value in DEFAULT_ACTION_ALIASES.items()}
ACTION_BLOCKERS={key:list(value) for key,value in DEFAULT_ACTION_BLOCKERS.items()}
TIER_ORDER=dict(DEFAULT_TIER_ORDER)


def _safe_text(value):
    return isinstance(value,str) and 0<len(value)<=MAX_TEXT and all(ord(char)>=32 for char in value)



def _casefold_text_list(values):
    if not isinstance(values,list):
        return []
    result=[]
    seen=set()
    for value in values:
        if not _safe_text(value):
            continue
        text=value.casefold()
        if text in seen:
            continue
        seen.add(text)
        result.append(text)
    return result


def _resolve_classification_rules(path=None):
    source="builtin-default"
    feature_systems=dict(DEFAULT_FEATURE_SYSTEMS)
    system_aliases={key:set(value) for key,value in DEFAULT_SYSTEM_ALIASES.items()}
    action_roles=dict(DEFAULT_ACTION_ROLES)
    action_aliases={key:set(value) for key,value in DEFAULT_ACTION_ALIASES.items()}
    action_blockers={key:list(value) for key,value in DEFAULT_ACTION_BLOCKERS.items()}
    tier_order=dict(DEFAULT_TIER_ORDER)

    target=pathlib.Path(path) if path is not None else CLASSIFICATION_RULES_PATH
    try:
        payload=json.loads(target.read_text(encoding="utf-8"))
    except OSError:
        return {
            "featureSystems":feature_systems,
            "systemAliases":system_aliases,
            "actionRoles":action_roles,
            "actionAliases":action_aliases,
            "actionBlockers":action_blockers,
            "tierOrder":tier_order,
            "version":source,
        }
    except json.JSONDecodeError:
        return {
            "featureSystems":feature_systems,
            "systemAliases":system_aliases,
            "actionRoles":action_roles,
            "actionAliases":action_aliases,
            "actionBlockers":action_blockers,
            "tierOrder":tier_order,
            "version":source,
        }

    if not isinstance(payload,dict) or payload.get("schemaVersion")!=CLASSIFICATION_RULES_SCHEMA_VERSION:
        return {
            "featureSystems":feature_systems,
            "systemAliases":system_aliases,
            "actionRoles":action_roles,
            "actionAliases":action_aliases,
            "actionBlockers":action_blockers,
            "tierOrder":tier_order,
            "version":source,
        }

    loaded_feature_systems={}
    raw_feature_systems=payload.get("featureSystems")
    if isinstance(raw_feature_systems,dict):
        for feature,mapping in raw_feature_systems.items():
            if not _safe_text(feature) or not isinstance(mapping,dict):
                continue
            identifier,label=mapping.get("systemId"),mapping.get("label")
            if _safe_text(identifier) and _safe_text(label):
                loaded_feature_systems[feature.casefold()]=(identifier,label)
    if loaded_feature_systems:
        feature_systems=loaded_feature_systems

    loaded_system_aliases={}
    raw_system_aliases=payload.get("systemAliases")
    if isinstance(raw_system_aliases,dict):
        for system,aliases in raw_system_aliases.items():
            if not _safe_text(system):
                continue
            values=set(_casefold_text_list(aliases))
            if values:
                loaded_system_aliases[system]=values
    if loaded_system_aliases:
        system_aliases=loaded_system_aliases

    loaded_action_roles={}
    raw_action_roles=payload.get("actionRoles")
    if isinstance(raw_action_roles,dict):
        for action,role in raw_action_roles.items():
            if _safe_text(action) and _safe_text(role):
                loaded_action_roles[action.casefold()]=role
    if loaded_action_roles:
        action_roles=loaded_action_roles

    loaded_action_aliases={}
    raw_action_aliases=payload.get("actionAliases")
    if isinstance(raw_action_aliases,dict):
        for action,aliases in raw_action_aliases.items():
            if not _safe_text(action):
                continue
            values=set(_casefold_text_list(aliases))
            if values:
                loaded_action_aliases[action.casefold()]=values
    if loaded_action_aliases:
        action_aliases=loaded_action_aliases

    loaded_action_blockers={}
    raw_action_blockers=payload.get("actionBlockers")
    if isinstance(raw_action_blockers,dict):
        for action,blockers in raw_action_blockers.items():
            if not _safe_text(action):
                continue
            values=_casefold_text_list(blockers)
            if values:
                loaded_action_blockers[action.casefold()]=values
    if loaded_action_blockers:
        action_blockers=loaded_action_blockers

    loaded_tier_order={}
    raw_tier_order=payload.get("tierOrder")
    if isinstance(raw_tier_order,dict):
        for name,rank in raw_tier_order.items():
            if _safe_text(name) and type(rank) is int and 0<=rank<=100:
                loaded_tier_order[name]=rank
    if set(DEFAULT_TIER_ORDER).issubset(loaded_tier_order):
        tier_order=loaded_tier_order

    source_version=payload.get("version")
    if isinstance(source_version,str) and source_version:
        source=source_version
    else:
        source=CLASSIFICATION_RULES_SCHEMA_VERSION

    return {
        "featureSystems":feature_systems,
        "systemAliases":system_aliases,
        "actionRoles":action_roles,
        "actionAliases":action_aliases,
        "actionBlockers":action_blockers,
        "tierOrder":tier_order,
        "version":source,
    }


_RULES=_resolve_classification_rules()
FEATURE_SYSTEMS=_RULES["featureSystems"]
SYSTEM_ALIASES=_RULES["systemAliases"]
ACTION_ROLES=_RULES["actionRoles"]
ACTION_ALIASES=_RULES["actionAliases"]
ACTION_BLOCKERS=_RULES["actionBlockers"]
TIER_ORDER=_RULES["tierOrder"]
CLASSIFICATION_RULES_VERSION=_RULES["version"]


def _tokens(value):
    if not isinstance(value,str): return set()
    values={item.casefold() for item in re.findall(r"[^\W_]+",value,flags=re.UNICODE)}
    values.update(item[:-3] for item in list(values) if len(item)>5 and item.endswith("ing"))
    return values


def _terminal_name(key):
    terminal=str(key).replace("/",".").split(".")[-1]
    words=re.findall(r"[^\W_]+",terminal,flags=re.UNICODE)
    return " ".join(words[-4:])[:100] or "Observed value"


def _resource_classification(key,name):
    words=_tokens(key)|_tokens(name)
    if words & {"coin","coins","cash","gem","gems","gold","token","tokens","credit","credits","money","currency"}:
        return "currency_candidate"
    if words & {"inventory","count","amount","capacity","slot","slots","ammo","ammunition"}:
        return "inventory_quantity_candidate"
    if words & {"health","damage","strength","agility","level","levels","xp","experience","rebirth","rebirths","score"}:
        return "progression_stat_candidate"
    return "observable_resource_candidate"


def _state_identity(change):
    if change.get("stateIdentityStatus")!="component-resolved":return None,None
    raw=change.get("stateIdentity")
    if not isinstance(raw,list) or not raw or len(raw)>32:return None,None
    normalized=[]
    for component in raw:
        if (not isinstance(component,dict) or not _safe_text(component.get("name"))
                or not _safe_text(component.get("className"))
                or type(component.get("ordinal")) is not int
                or not 1<=component["ordinal"]<=1_000_000):
            return None,None
        normalized.append({"name":component["name"],"className":component["className"],
            "ordinal":component["ordinal"]})
    key=json.dumps(normalized,sort_keys=True,separators=(",",":"),ensure_ascii=False)
    return normalized,key


def _tier(feature=None,events=None):
    events=events or []
    if any(item.get("observableOutcomeCandidate") is not None for item in events):
        return "observable_outcome_candidate_unverified"
    if any(_changes(item) for item in events): return "temporal_state_correlation"
    if events or (feature and feature.get("interactionEvents",0)>0): return "interaction_observed"
    return "structural_candidate"


def _better(left,right):
    return right if TIER_ORDER[right]>TIER_ORDER[left] else left


def _changes(event):
    candidates=[]
    raw=event.get("stateChanges")
    if isinstance(raw,list): candidates.extend(raw)
    if not candidates and isinstance(event.get("observationWindows"),list):
        for window in event["observationWindows"]:
            if isinstance(window,dict) and isinstance(window.get("stateChanges"),list):
                candidates.extend(window["stateChanges"])
    result=[];seen=set()
    for item in candidates:
        if not isinstance(item,dict): continue
        key=item.get("key") or item.get("path")
        before,after=item.get("before"),item.get("after")
        if (not _safe_text(key) or type(before) not in SCALARS or type(after) not in SCALARS
                or len(str(before))>100 or len(str(after))>100):
            continue
        state_identity,state_identity_key=_state_identity(item)
        identity=(key,state_identity_key,type(before).__name__,str(before),
            type(after).__name__,str(after))
        if identity in seen: continue
        seen.add(identity)
        change={"key":key,"before":before,"after":after,
            "stateIdentityKey":state_identity_key}
        if state_identity is not None:
            change["stateIdentityStatus"]="component-resolved"
            change["stateIdentity"]=state_identity
        result.append(change)
        if len(result)>=MAX_CHANGES: break
    return result


def _action(event):
    workflow=event.get("workflow")
    value=workflow.get("action") if isinstance(workflow,dict) else None
    if not _safe_text(value):
        value=event.get("actionKind")
    if not _safe_text(value): return None
    return value.casefold()


def _validate_plan(plan):
    if not isinstance(plan,dict): raise ValueError("gameplay plan must be an object")
    integrity=plan.get("integrity")
    if (not isinstance(integrity,dict) or integrity.get("scanComplete") is not True
            or type(integrity.get("placeId")) is not int or integrity["placeId"]<=0
            or not _safe_text(integrity.get("scanId"))):
        raise ValueError("complete validated scan required")
    features=plan.get("features")
    history=plan.get("observedInteractionHistory",[])
    if not isinstance(features,list) or len(features)>MAX_FEATURES:
        raise ValueError("invalid gameplay feature inventory")
    if not isinstance(history,list) or len(history)>MAX_EVENTS:
        raise ValueError("invalid gameplay interaction history")
    for feature in features:
        if not isinstance(feature,dict) or not _safe_text(feature.get("feature")):
            raise ValueError("invalid gameplay feature")
        for field in ("interactionEvents","observableOutcomeCandidates",
                      "featureStateCorrelations","featureGuiCorrelations"):
            if type(feature.get(field,0)) is not int or feature.get(field,0)<0:
                raise ValueError("invalid gameplay evidence counter")
    for event in history:
        if not isinstance(event,dict): raise ValueError("invalid gameplay event")
        workflow=event.get("workflow")
        if (event.get("outcomeVerified") is True
                or (isinstance(workflow,dict) and workflow.get("verified") is True)):
            raise ValueError("passive gameplay event claims verified outcome")
        candidate=event.get("observableOutcomeCandidate")
        if candidate is not None:
            if (not isinstance(candidate,dict)
                    or candidate.get("classification")!="feature-consistent-observable-change"
                    or any(candidate.get(field) is not False for field in (
                        "sourceAuthenticityVerified","causalityProven",
                        "serverAuthorityVerified","gameplayVerified"))):
                raise ValueError("invalid observable outcome candidate")
    return integrity,features,history


def _systems(features,history):
    by_feature={item["feature"]:item for item in features}
    events_by_feature={name:[] for name in by_feature}
    for event in history:
        name=event.get("featureCandidate")
        if name in events_by_feature: events_by_feature[name].append(event)
    systems={};omitted=0
    ordered=sorted(by_feature.items(),key=lambda entry:(
        0 if entry[0] in FEATURE_SYSTEMS else 1,
        0 if entry[1].get("interactionEvents",0)>0 or events_by_feature[entry[0]] else 1,
        entry[0]))
    for name,item in ordered:
        mapping=FEATURE_SYSTEMS.get(name)
        if mapping is None:
            slug=re.sub(r"[^a-z0-9]+","_",name.casefold()).strip("_")[:40] or "unknown"
            identity=hashlib.sha256(name.encode("utf-8")).hexdigest()[:12]
            identifier,label="feature_"+slug+"_"+identity,"Feature candidate: "+name
        else:
            identifier,label=mapping
        events=events_by_feature[name]
        evidence=item.get("evidence")
        readiness=item.get("readiness")
        if (not events and item.get("interactionEvents",0)==0
                and ((isinstance(evidence,dict) and evidence.get("status")=="not-discovered")
                     or (isinstance(readiness,dict) and readiness.get("discovered") is False))):
            continue
        if identifier not in systems and len(systems)>=MAX_SYSTEMS:
            omitted+=1
            continue
        tier=_tier(item,events)
        system=systems.setdefault(identifier,{"id":identifier,"label":label,
            "sourceFeatures":[],"evidenceTier":"structural_candidate",
            "observedInteractions":0,"observableOutcomeCandidates":0,
            "classification":"composable_system_candidate",
            "systemVerified":False,"causalityProven":False,"gameplayVerified":False})
        system["sourceFeatures"].append(name)
        system["evidenceTier"]=_better(system["evidenceTier"],tier)
        system["observedInteractions"]+=item.get("interactionEvents",0)
        system["observableOutcomeCandidates"]+=item.get("observableOutcomeCandidates",0)
    return [systems[identifier] for identifier in sorted(systems)],omitted


def _resources(history):
    collected={}
    for event in history:
        action=_action(event)
        feature=event.get("featureCandidate") if _safe_text(event.get("featureCandidate")) else None
        for change in _changes(event):
            before,after=change["before"],change["after"]
            if type(before) not in (int,float) or type(after) not in (int,float) or before==after:
                continue
            key=change["key"];name=_terminal_name(key)
            resource_key=(key,change["stateIdentityKey"])
            item=collected.setdefault(resource_key,{"name":name,
                "stateIdentity":change.get("stateIdentity"),"observedDirections":set(),
                "observedActions":set(),"sourceFeatures":set(),"observationCount":0,
                "classification":_resource_classification(key,name)})
            item["observedDirections"].add("increase" if after>before else "decrease")
            if action:item["observedActions"].add(action)
            if feature:item["sourceFeatures"].add(feature)
            item["observationCount"]+=1
    result=[]
    for resource_key,item in sorted(collected.items(),key=lambda value:(
            value[1]["name"],value[0][0],value[0][1] or "")):
        key,state_identity_key=resource_key;name=item["name"]
        slug=re.sub(r"[^a-z0-9]+","_",name.casefold()).strip("_")[:40] or "value"
        identity=hashlib.sha256((key+"\n"+(state_identity_key or "")).encode(
            "utf-8")).hexdigest()[:12]
        result.append({"id":"resource_"+slug+"_"+identity,
            "name":name,"classification":item["classification"],"sourceKeys":[key],
            "identityMode":"component-resolved" if state_identity_key else "legacy-flat-path",
            "stateIdentity":item["stateIdentity"],
            "observedDirections":sorted(item["observedDirections"]),
            "observedActions":sorted(item["observedActions"]),
            "sourceFeatures":sorted(item["sourceFeatures"]),
            "observationCount":item["observationCount"],
            "authority":"client_visible","causalityProven":False,"gameplayVerified":False})
    return result


def _actions(history,resources):
    resource_by_key={(key,json.dumps(item["stateIdentity"],sort_keys=True,
        separators=(",",":"),ensure_ascii=False) if item["stateIdentity"] else None):item
        for item in resources for key in item["sourceKeys"]}
    grouped={}
    for event in history:
        action=_action(event)
        if action is None: continue
        item=grouped.setdefault(action,{"id":action,"role":ACTION_ROLES.get(action,"observed_action"),
            "sourceFeatures":set(),"paths":set(),"effects":{},"interactionCount":0,
            "evidenceTier":"interaction_observed"})
        item["interactionCount"]+=1
        if _safe_text(event.get("featureCandidate")):item["sourceFeatures"].add(event["featureCandidate"])
        if _safe_text(event.get("path")) and len(item["paths"])<8:item["paths"].add(event["path"])
        item["evidenceTier"]=_better(item["evidenceTier"],_tier(events=[event]))
        for change in _changes(event):
            resource=resource_by_key.get((change["key"],change["stateIdentityKey"]))
            if resource is None: continue
            before,after=change["before"],change["after"]
            if type(before) in (int,float) and type(after) in (int,float) and before!=after:
                effect=item["effects"].setdefault(resource["id"],
                    {"resource":resource["name"],"directions":set()})
                effect["directions"].add("increase" if after>before else "decrease")
    result=[]
    for action,item in sorted(grouped.items()):
        result.append({"id":action,"role":item["role"],
            "sourceFeatures":sorted(item["sourceFeatures"]),"observedPaths":sorted(item["paths"]),
            "resourceEffects":[{"resourceId":resource_id,"resource":effect["resource"],
                "directions":sorted(effect["directions"])}
                for resource_id,effect in sorted(item["effects"].items())],
            "interactionCount":item["interactionCount"],"evidenceTier":item["evidenceTier"],
            "classification":"observed_client_interaction",
            "interactionMechanismVerified":False,"causalityProven":False,
            "replayable":False,"gameplayVerified":False})
    return result


def _relationships(actions):
    result=[]
    for action in actions:
        for effect in action["resourceEffects"]:
            for direction in effect["directions"]:
                result.append({"sourceType":"observed_action","sourceId":action["id"],
                    "targetType":"observable_resource","targetId":effect["resourceId"],
                    "targetLabel":effect["resource"],
                    "relationship":"temporally_followed_by_"+direction,
                    "evidenceTier":action["evidenceTier"],"causalityProven":False})
    for index,item in enumerate(result):item["id"]=f"relationship_{index:04d}"
    return result


def _loops(actions,resources):
    resources_by_id={item["id"]:item for item in resources}
    def labels(identifiers):
        return sorted(resources_by_id[value]["name"] for value in identifiers)
    loops=[]
    for action in actions:
        increases={e["resourceId"] for e in action["resourceEffects"] if "increase" in e["directions"]}
        decreases={e["resourceId"] for e in action["resourceEffects"] if "decrease" in e["directions"]}
        if increases and decreases:
            loop_id="companion_acquisition" if (action["role"]=="acquire_item" and any(
                resources_by_id[value]["classification"]=="inventory_quantity_candidate"
                for value in increases)) else "resource_conversion"
            loops.append({"id":loop_id,"label":"Companion or item acquisition" if loop_id=="companion_acquisition" else "Resource conversion",
                "stepActionIds":[action["id"]],"inputResourceIds":sorted(decreases),
                "inputResources":labels(decreases),"outputResourceIds":sorted(increases),
                "outputResources":labels(increases),"evidenceTier":action["evidenceTier"],
                "classification":"observed_transition_pattern","completedLoopObserved":False,
                "causalityProven":False,"replayable":False,"gameplayVerified":False})
    generated=[action for action in actions if action["role"] in ("generate_resource","collect_resource")]
    converted=[action for action in actions if action["role"]=="convert_resource"]
    for source in generated:
        source_up={e["resourceId"] for e in source["resourceEffects"] if "increase" in e["directions"]}
        for target in converted:
            target_down={e["resourceId"] for e in target["resourceEffects"] if "decrease" in e["directions"]}
            shared=source_up&target_down
            if shared:
                outputs={e["resourceId"] for e in target["resourceEffects"] if "increase" in e["directions"]}
                loops.append({"id":"accumulate_and_convert","label":"Accumulate and convert resources",
                    "stepActionIds":[source["id"],target["id"]],"inputResourceIds":[],
                    "inputResources":[],"intermediateResourceIds":sorted(shared),
                    "intermediateResources":labels(shared),"outputResourceIds":sorted(outputs),
                    "outputResources":labels(outputs),
                    "evidenceTier":_better(source["evidenceTier"],target["evidenceTier"]),
                    "classification":"cross_interaction_progression_hypothesis",
                    "completedLoopObserved":False,"causalityProven":False,
                    "replayable":False,"gameplayVerified":False})
    unique={}
    for item in loops: unique.setdefault(item["id"],item)
    return [unique[key] for key in sorted(unique)]


def _objectives(systems,resources,actions):
    objectives=[]
    for resource in resources:
        if "increase" in resource["observedDirections"]:
            objectives.append({"kind":"resource_accumulation","label":"Accumulate "+resource["name"],
                "targetIds":[resource["id"]],"evidenceTier":"temporal_state_correlation",
                "classification":"objective_candidate","primaryObjectiveVerified":False})
    if any(system["id"]=="companion_collection" for system in systems) and any(
            action["role"]=="acquire_item" for action in actions):
        objectives.append({"kind":"collection_progression","label":"Acquire collectible companions or items",
            "targetIds":["companion_collection"],"evidenceTier":max(
                (action["evidenceTier"] for action in actions if action["role"]=="acquire_item"),
                key=lambda tier:TIER_ORDER[tier]),"classification":"objective_candidate",
            "primaryObjectiveVerified":False})
    if any(system["id"]=="combat" for system in systems):
        objectives.append({"kind":"combat_progression","label":"Participate in combat encounters",
            "targetIds":["combat"],"evidenceTier":next(
                system["evidenceTier"] for system in systems if system["id"]=="combat"),
            "classification":"objective_candidate","primaryObjectiveVerified":False})
    objectives.sort(key=lambda item:(-TIER_ORDER[item["evidenceTier"]],item["kind"],item["label"]))
    for index,item in enumerate(objectives):
        identity=hashlib.sha256((item["kind"]+"\n"+"\n".join(item["targetIds"])).encode(
            "utf-8")).hexdigest()[:12]
        item["id"]="objective_"+item["kind"]+"_"+identity;item["rank"]=index+1
    return objectives




def _max_tier(values):
    valid=[value for value in values if value in TIER_ORDER]
    return max(valid,key=lambda value:TIER_ORDER[value]) if valid else "structural_candidate"


def _mechanic_candidates(systems,actions,resources,loops):
    systems_by_id={item["id"]:item for item in systems}
    resources_by_id={item["id"]:item for item in resources}
    action_by_id={item["id"]:item for item in actions}

    def action_ids_for(*roles):
        return sorted(item["id"] for item in actions if item["role"] in roles)

    def resource_ids_from(action_ids,directions):
        values=set()
        for action_id in action_ids:
            action=action_by_id.get(action_id)
            if not action:
                continue
            for effect in action["resourceEffects"]:
                if any(direction in effect["directions"] for direction in directions):
                    values.add(effect["resourceId"])
        return sorted(values)

    candidates=[]

    farming_actions=action_ids_for("generate_resource","collect_resource")
    if farming_actions:
        farm_resources=resource_ids_from(farming_actions,{"increase"})
        candidates.append({"id":"resource_farming","category":"farming",
            "label":"Resource generation loop","benefit":"Automate repeated resource gain interactions",
            "systemIds":[identifier for identifier in ("resource_progression",) if identifier in systems_by_id],
            "actionIds":farming_actions,"resourceIds":farm_resources,
            "resourceLabels":[resources_by_id[value]["name"] for value in farm_resources if value in resources_by_id],
            "prerequisites":["selected_target_identity","interaction_mechanism","failure_outcomes"],
            "multiStepPotential":bool(any(loop["id"]=="accumulate_and_convert" for loop in loops)),
            "automationPotential":"bounded-trial-candidate",
            "evidenceTier":_max_tier([action_by_id[value]["evidenceTier"] for value in farming_actions]),
            "status":"candidate_with_observed_interaction",
            "runtimeVerified":False,"gameplayVerified":False})

    conversion_actions=action_ids_for("convert_resource")
    if conversion_actions:
        outputs=resource_ids_from(conversion_actions,{"increase"})
        candidates.append({"id":"resource_conversion","category":"progression",
            "label":"Sell or convert resources","benefit":"Turn farmed resources into progression currency",
            "systemIds":[identifier for identifier in ("commerce","resource_progression") if identifier in systems_by_id],
            "actionIds":conversion_actions,"resourceIds":outputs,
            "resourceLabels":[resources_by_id[value]["name"] for value in outputs if value in resources_by_id],
            "prerequisites":["sell_location","capacity_state","interaction_mechanism","failure_outcomes"],
            "multiStepPotential":True,"automationPotential":"bounded-trial-candidate",
            "evidenceTier":_max_tier([action_by_id[value]["evidenceTier"] for value in conversion_actions]),
            "status":"candidate_with_observed_interaction",
            "runtimeVerified":False,"gameplayVerified":False})

    hatch_actions=action_ids_for("acquire_item")
    if hatch_actions or "companion_collection" in systems_by_id:
        tiers=[action_by_id[value]["evidenceTier"] for value in hatch_actions]
        if "companion_collection" in systems_by_id:
            tiers.append(systems_by_id["companion_collection"]["evidenceTier"])
        inventory_growth=[item["id"] for item in resources
            if item["classification"]=="inventory_quantity_candidate"]
        candidates.append({"id":"egg_hatching_progression","category":"progression",
            "label":"Companion or egg hatching progression",
            "benefit":"Acquire companions/items to improve progression and unlock systems",
            "systemIds":[identifier for identifier in ("companion_collection","commerce") if identifier in systems_by_id],
            "actionIds":hatch_actions,"resourceIds":inventory_growth,
            "resourceLabels":[resources_by_id[value]["name"] for value in inventory_growth if value in resources_by_id],
            "prerequisites":["selected_target_identity","resource_requirement","hatch_result_observation","failure_outcomes"],
            "multiStepPotential":True,
            "automationPotential":"bounded-trial-candidate" if hatch_actions else "evidence-only",
            "evidenceTier":_max_tier(tiers),
            "status":"candidate_with_observed_interaction" if hatch_actions else "insufficient_interaction_evidence",
            "runtimeVerified":False,"gameplayVerified":False})

    reward_actions=action_ids_for("collect_reward")
    if reward_actions or "reward_collection" in systems_by_id:
        tiers=[action_by_id[value]["evidenceTier"] for value in reward_actions]
        if "reward_collection" in systems_by_id:
            tiers.append(systems_by_id["reward_collection"]["evidenceTier"])
        candidates.append({"id":"reward_collection_cycle","category":"progression",
            "label":"Reward collection cycle",
            "benefit":"Claim recurring rewards to accelerate progression",
            "systemIds":[identifier for identifier in ("reward_collection","task_progression") if identifier in systems_by_id],
            "actionIds":reward_actions,"resourceIds":resource_ids_from(reward_actions,{"increase"}),
            "resourceLabels":[resources_by_id[value]["name"] for value in resource_ids_from(reward_actions,{"increase"}) if value in resources_by_id],
            "prerequisites":["selected_target_identity","interaction_mechanism","failure_outcomes"],
            "multiStepPotential":True,
            "automationPotential":"bounded-trial-candidate" if reward_actions else "evidence-only",
            "evidenceTier":_max_tier(tiers),
            "status":"candidate_with_observed_interaction" if reward_actions else "insufficient_interaction_evidence",
            "runtimeVerified":False,"gameplayVerified":False})

    rebirth_actions=action_ids_for("prestige")
    if rebirth_actions or "prestige_progression" in systems_by_id:
        tiers=[action_by_id[value]["evidenceTier"] for value in rebirth_actions]
        if "prestige_progression" in systems_by_id:
            tiers.append(systems_by_id["prestige_progression"]["evidenceTier"])
        candidates.append({"id":"rebirth_cycle","category":"progression",
            "label":"Rebirth or prestige cycle",
            "benefit":"Reset-based progression routing for long-term gains",
            "systemIds":[identifier for identifier in ("prestige_progression","resource_progression") if identifier in systems_by_id],
            "actionIds":rebirth_actions,"resourceIds":resource_ids_from(rebirth_actions,{"decrease","increase"}),
            "resourceLabels":[resources_by_id[value]["name"] for value in resource_ids_from(rebirth_actions,{"decrease","increase"}) if value in resources_by_id],
            "prerequisites":["resource_requirement","selected_target_identity","failure_outcomes"],
            "multiStepPotential":True,
            "automationPotential":"bounded-trial-candidate" if rebirth_actions else "evidence-only",
            "evidenceTier":_max_tier(tiers),
            "status":"candidate_with_observed_interaction" if rebirth_actions else "insufficient_interaction_evidence",
            "runtimeVerified":False,"gameplayVerified":False})

    travel_actions=action_ids_for("navigate")
    if travel_actions or "navigation" in systems_by_id:
        tiers=[action_by_id[value]["evidenceTier"] for value in travel_actions]
        if "navigation" in systems_by_id:
            tiers.append(systems_by_id["navigation"]["evidenceTier"])
        candidates.append({"id":"travel_progression","category":"navigation",
            "label":"Travel and world progression",
            "benefit":"Move between gameplay areas required for progression chains",
            "systemIds":[identifier for identifier in ("navigation",) if identifier in systems_by_id],
            "actionIds":travel_actions,"resourceIds":[],"resourceLabels":[],
            "prerequisites":["selected_target_identity","navigation_contract","arrival_observation"],
            "multiStepPotential":True,
            "automationPotential":"bounded-trial-candidate" if travel_actions else "evidence-only",
            "evidenceTier":_max_tier(tiers),
            "status":"candidate_with_observed_interaction" if travel_actions else "insufficient_interaction_evidence",
            "runtimeVerified":False,"gameplayVerified":False})

    combat_actions=action_ids_for("combat_action")
    if combat_actions or "combat" in systems_by_id:
        tiers=[action_by_id[value]["evidenceTier"] for value in combat_actions]
        if "combat" in systems_by_id:
            tiers.append(systems_by_id["combat"]["evidenceTier"])
        candidates.append({"id":"combat_assist","category":"combat",
            "label":"Combat interaction assist",
            "benefit":"Assist repeated combat actions within client-visible constraints",
            "systemIds":[identifier for identifier in ("combat",) if identifier in systems_by_id],
            "actionIds":combat_actions,
            "resourceIds":resource_ids_from(combat_actions,{"increase","decrease"}),
            "resourceLabels":[resources_by_id[value]["name"] for value in resource_ids_from(combat_actions,{"increase","decrease"}) if value in resources_by_id],
            "prerequisites":["target_identity","interaction_mechanism","game_restrictions"],
            "multiStepPotential":False,
            "automationPotential":"bounded-trial-candidate" if combat_actions else "evidence-only",
            "evidenceTier":_max_tier(tiers),
            "status":"candidate_with_observed_interaction" if combat_actions else "insufficient_interaction_evidence",
            "runtimeVerified":False,"gameplayVerified":False})

    for item in candidates:
        item["benefitScore"]=sum((
            40 if item["status"]=="candidate_with_observed_interaction" else 10,
            15 if item["multiStepPotential"] else 0,
            10 if item["automationPotential"]=="bounded-trial-candidate" else 0,
            5*len(item["actionIds"]),
            2*len(item["resourceIds"]),
            5*TIER_ORDER.get(item["evidenceTier"],0),
        ))

    candidates.sort(key=lambda item:(-item["benefitScore"],-TIER_ORDER.get(item["evidenceTier"],0),item["id"]))
    for index,item in enumerate(candidates,1):
        item["rank"]=index
    return candidates

def _opportunities(systems,actions):
    values=[]
    for system in systems:
        sources=system["sourceFeatures"]
        related=([action for action in actions
                  if any(feature in sources for feature in action["sourceFeatures"])]
                 if sources else [action for action in actions if action["resourceEffects"]])
        tier=system["evidenceTier"]
        if related:
            tier=max([tier]+[item["evidenceTier"] for item in related],key=lambda value:TIER_ORDER[value])
        blockers={"permitted_action_contract","live_failure_validation","clean_stop_behavior"}
        for action in related:blockers.update(ACTION_BLOCKERS.get(action["id"],("interaction_mechanism","observable_result")))
        if not related:blockers.add("observed_interaction_evidence")
        values.append({"id":system["id"],"label":system["label"],"evidenceTier":tier,
            "observedActionIds":sorted(item["id"] for item in related),
            "status":"blocked_pending_action_contract" if related else "insufficient_interaction_evidence",
            "blockers":sorted(blockers),"implementationReady":False,"liveVerified":False})
    return values


def _request(plan,systems,resources,actions,opportunities):
    request=plan.get("requestedCapability")
    if request is None:return None
    if not _safe_text(request):raise ValueError("invalid requested capability")
    words=_tokens(request)
    matched_systems=[]
    for system in systems:
        aliases=set(SYSTEM_ALIASES.get(system["id"],set()))|_tokens(system["label"])
        for source in system["sourceFeatures"]:aliases.update(_tokens(source))
        if words&aliases:matched_systems.append(system["id"])
    matched_systems.sort()
    matched_actions=sorted(action["id"] for action in actions
        if words&ACTION_ALIASES.get(action["id"],{action["id"]}))
    matched_resource_items=[resource for resource in resources if words&_tokens(resource["name"])]
    matched_resources=sorted({resource["name"] for resource in matched_resource_items})
    matched_resource_ids=sorted(resource["id"] for resource in matched_resource_items)
    tiers=[system["evidenceTier"] for system in systems if system["id"] in matched_systems]
    tiers.extend(action["evidenceTier"] for action in actions if action["id"] in matched_actions)
    tier=max(tiers,key=lambda value:TIER_ORDER[value]) if tiers else "structural_candidate"
    blockers={"permitted_action_contract","live_failure_validation","clean_stop_behavior"}
    for action in matched_actions:blockers.update(ACTION_BLOCKERS.get(action,()))
    for opportunity in opportunities:
        if opportunity["id"] in matched_systems:blockers.update(opportunity["blockers"])
    if words.intersection({"hatch","egg","eggs"}):
        blockers.update({"egg_selection_observation","affordability_and_cost_observation",
                         "inventory_capacity_observation","hatch_result_observation"})
    if words.intersection({"auto","automatic","multi","multiple"}):
        blockers.update({"mode_selection_observation","rate_limit_contract"})
    if not matched_systems and not matched_actions and not matched_resources:
        status="unsupported_by_current_evidence";blockers.add("matching_client_visible_evidence")
    elif matched_actions:
        status="blocked_pending_action_contract"
    else:
        status="insufficient_interaction_evidence"
    return {"request":request,"matchedSystems":matched_systems,
        "matchedObservedActions":matched_actions,"matchedResources":matched_resources,
        "matchedResourceIds":matched_resource_ids,
        "evidenceTier":tier,"status":status,"blockers":sorted(blockers),
        "implementationReady":False,"runtimeVerified":False,"gameplayVerified":False}


def _gap_category(identifier):
    if identifier=="permitted_action_contract":return "operator-review",False
    if identifier=="clean_stop_behavior":return "generation-contract",False
    if identifier=="matching_client_visible_evidence":return "client-evidence",True
    if identifier in ("game_restrictions","live_failure_validation"):
        return "live-validation",True
    return "client-observation",True


def _evidence_gaps(opportunities,request):
    sources={}
    for opportunity in opportunities:
        for blocker in opportunity["blockers"]:
            sources.setdefault(blocker,set()).add(opportunity["id"])
    request_blockers=set(request["blockers"]) if request else set()
    for blocker in request_blockers:sources.setdefault(blocker,set())
    result=[]
    for identifier in sorted(sources):
        category,live=_gap_category(identifier)
        result.append({"id":identifier,"category":category,"status":"unresolved",
            "sourceOpportunityIds":sorted(sources[identifier]),
            "requestRelevant":identifier in request_blockers,
            "liveObservationRequired":live,"implementationReady":False,
            "sourceAuthenticityVerified":False,"causalityProven":False,
            "runtimeVerified":False,"gameplayVerified":False})
    return result


def _profile_index(systems,resources,actions,relationships,loops,objectives,mechanics,
        opportunities,gaps,omitted_systems):
    return {"schemaVersion":"110.game-profile-index.1",
        "classificationRulesVersion":CLASSIFICATION_RULES_VERSION,
        "model":"provider-independent-composable-profile","singleGenreAssumed":False,
        "systemInventoryTruncated":omitted_systems>0,
        "omittedSystemCandidates":omitted_systems,
        "systemIds":sorted(item["id"] for item in systems),
        "resourceIds":sorted(item["id"] for item in resources),
        "observedActionIds":sorted(item["id"] for item in actions),
        "relationshipIds":sorted(item["id"] for item in relationships),
        "progressionLoopIds":sorted(item["id"] for item in loops),
        "objectiveIds":sorted(item["id"] for item in objectives),
        "mechanicCandidateIds":sorted(item["id"] for item in mechanics),
        "automationOpportunityIds":sorted(item["id"] for item in opportunities),
        "evidenceGapIds":sorted(item["id"] for item in gaps),
        "implementationReady":False,"runtimeVerified":False,"gameplayVerified":False}


def analyze(plan):
    integrity,features,history=_validate_plan(plan)
    systems,omitted_systems=_systems(features,history)
    resources=_resources(history)
    actions=_actions(history,resources)
    if (resources
            and any(action.get("role") in {"generate_resource", "convert_resource"} for action in actions)
            and not any(system["id"]=="resource_progression" for system in systems)):
        if len(systems)<MAX_SYSTEMS:
            systems.append({"id":"resource_progression","label":"Observable resources and progression state",
                "sourceFeatures":[],"evidenceTier":"temporal_state_correlation",
                "observedInteractions":sum(item["interactionCount"] for item in actions),
                "observableOutcomeCandidates":sum(item["evidenceTier"]=="observable_outcome_candidate_unverified" for item in actions),
                "classification":"composable_system_candidate","systemVerified":False,
                "causalityProven":False,"gameplayVerified":False})
        else:
            omitted_systems+=1
    systems.sort(key=lambda item:item["id"])
    relationships=_relationships(actions)
    loops=_loops(actions,resources)
    objectives=_objectives(systems,resources,actions)
    mechanics=_mechanic_candidates(systems,actions,resources,loops)
    opportunities=_opportunities(systems,actions)
    request=_request(plan,systems,resources,actions,opportunities)
    gaps=_evidence_gaps(opportunities,request)
    profile=_profile_index(systems,resources,actions,relationships,loops,objectives,
        mechanics,opportunities,gaps,omitted_systems)
    result={"schemaVersion":SCHEMA_VERSION,"placeId":integrity["placeId"],
        "scanId":integrity["scanId"],"model":"composable_capabilities","genre":None,
        "classificationRulesVersion":CLASSIFICATION_RULES_VERSION,
        "profileIndex":profile,"objectiveCandidates":objectives,"mechanicCandidates":mechanics,
        "systems":systems,"resources":resources,"observedActions":actions,
        "progressionRelationships":relationships,"progressionLoops":loops,
        "automationOpportunities":opportunities,"evidenceGaps":gaps,
        "requestedCapabilityAssessment":request,
        "summary":{"objectiveCandidates":len(objectives),"mechanicCandidates":len(mechanics),
            "topAutomationMechanic":mechanics[0]["id"] if mechanics else None,
            "systems":len(systems),"omittedSystemCandidates":omitted_systems,
            "resources":len(resources),"observedActions":len(actions),
            "progressionRelationships":len(relationships),"progressionLoops":len(loops),
            "evidenceGaps":len(gaps),"requestRelevantEvidenceGaps":sum(
                item["requestRelevant"] for item in gaps),"implementationReadyOpportunities":0},
        "claims":{"sourceAuthenticityVerified":False,"primaryObjectiveVerified":False,
            "causalityProven":False,"serverAuthorityVerified":False,"replayable":False,
            "runtimeVerified":False,"gameplayVerified":False,"actionOutcomesVerified":False},
        "limitations":["Client-visible evidence only","Names are structural candidates, not mechanics",
            "Temporal state changes do not prove causality","No server-only information or remote payload inference",
            "Automation requires a permitted reviewed action contract and live failure validation"]}
    return result


def validate(document,plan):
    expected=analyze(plan)
    if document!=expected:raise ValueError("gameplay understanding does not match source plan")
    return document


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan");parser.add_argument("--output",default="build/gameplay-understanding.json")
    args=parser.parse_args()
    try:
        raw=pathlib.Path(args.plan).read_bytes()
        if len(raw)>20_000_000:raise ValueError("gameplay source plan too large")
        result=analyze(json.loads(raw))
        target=pathlib.Path(args.output);target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text(json.dumps(result,indent=2,sort_keys=True,ensure_ascii=False)+"\n",encoding="utf-8")
        print("Gameplay understanding:",target)
        return 0
    except (OSError,ValueError,TypeError,KeyError,json.JSONDecodeError) as exc:
        print("GAMEPLAY UNDERSTANDING BLOCKED:",exc,file=sys.stderr);return 2


if __name__=="__main__":sys.exit(main())
