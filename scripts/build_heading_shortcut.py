"""Build the Shortcut that add_heading runs.

Things only exposes "Create Heading" as an Apple Shortcuts action, so the
add_heading tool needs this Shortcut in the user's library. Usage:

    python3 scripts/build_heading_shortcut.py /tmp/unsigned.shortcut
    shortcuts sign --mode people-who-know-me --input /tmp/unsigned.shortcut \
        --output "/tmp/Things MCP Create Heading.shortcut"
    open "/tmp/Things MCP Create Heading.shortcut"   # then click "Add Shortcut"

Never commit a signed file: "people-who-know-me" signatures identify the signer.

Input (a .json file): {"project_id": "...", "title": "..."}. Output: "OK",
"ERROR: project not found" or "ERROR: missing project_id or title". The
Shortcut finds the Things project with that ID (type "project" only) and
creates the heading only if the found item's ID equals the requested one.
The "missing" check only catches an absent key: Shortcuts treats an empty
text as a value, so an empty title still creates a blank heading. add_heading
rejects empty input before it runs the Shortcut; do not run it by hand.
"""
import plistlib
import sys
import uuid

BUNDLE, TEAM = "com.culturedcode.ThingsMac", "JLMPQHK86H"
U = {k: str(uuid.uuid5(uuid.NAMESPACE_URL, "things-mcp-create-heading/" + k)).upper()
     for k in ("dict", "pid", "title", "find", "foundid", "if", "heading",
               "ifpid", "iftitle", "endif", "endifpid", "endiftitle")}

def out(key, name, aggr=None):
    v = {"OutputUUID": U[key], "OutputName": name, "Type": "ActionOutput"}
    if aggr:
        v["Aggrandizements"] = aggr
    return v

def attach(v):
    return {"Value": v, "WFSerializationType": "WFTextTokenAttachment"}

def text(v):
    return {"Value": {"string": "￼", "attachmentsByRange": {"{0, 1}": v}},
            "WFSerializationType": "WFTextTokenString"}

def action(ident, **params):
    return {"WFWorkflowActionIdentifier": ident, "WFWorkflowActionParameters": params}

def has_value(group, key, name):
    return action("is.workflow.actions.conditional", GroupingIdentifier=U[group], WFControlFlowMode=0,
                  WFCondition=100, WFInput={"Type": "Variable", "Variable": attach(out(key, name))})

MISSING = "ERROR: missing project_id or title"

def otherwise(group):
    return action("is.workflow.actions.conditional", GroupingIdentifier=U[group], WFControlFlowMode=1)

def end_if(group, key):
    return action("is.workflow.actions.conditional", GroupingIdentifier=U[group], WFControlFlowMode=2,
                  UUID=U[key])

def respond(message):
    return action("is.workflow.actions.output", WFNoOutputSurfaceBehavior="Respond", WFOutput=message)

ID_PROP = [{"Type": "WFPropertyVariableAggrandizement", "PropertyName": "id",
            "PropertyUserInfo": {"WFLinkEntityContentPropertyUserInfoPropertyIdentifier": "id"}}]

actions = [
    action("is.workflow.actions.detect.dictionary", UUID=U["dict"],
           WFInput=attach({"Type": "ExtensionInput"})),
    action("is.workflow.actions.getvalueforkey", UUID=U["pid"], CustomOutputName="Project ID",
           WFDictionaryKey="project_id", WFInput=attach(out("dict", "Dictionary"))),
    action("is.workflow.actions.getvalueforkey", UUID=U["title"], CustomOutputName="Heading Title",
           WFDictionaryKey="title", WFInput=attach(out("dict", "Dictionary"))),
    has_value("ifpid", "pid", "Project ID"),
    has_value("iftitle", "title", "Heading Title"),
    action(BUNDLE + ".TAIItemEntity", UUID=U["find"],
           WFContentItemLimitEnabled=True, WFContentItemLimitNumber=1.0,
           WFContentItemFilter={
               "Value": {"WFActionParameterFilterPrefix": 1,
                         "WFContentPredicateBoundedDate": False,
                         "WFActionParameterFilterTemplates": [
                             {"Property": "id", "Operator": 4, "Removable": True,
                              "Values": {"String": text(out("pid", "Project ID"))}},
                             {"Property": "type", "Operator": 4, "Removable": True,
                              # The form the Shortcuts app itself writes for this row; a
                              # WFLinkEnumerationSubstitutableState string imports blank.
                              "Values": {"Enumeration": {
                                  "WFSerializationType": "WFLinkDynamicOptionSubstitutableState",
                                  "Value": {"value": "project", "identifier": "project",
                                            "title": {"key": "Project"},
                                            "subtitle": {"key": "Project"}}}}}]},
               "WFSerializationType": "WFContentPredicateTableTemplate"}),
    # Safety guard: only continue if the found item's ID really equals the requested ID.
    action("is.workflow.actions.gettext", UUID=U["foundid"], CustomOutputName="Found ID",
           WFTextActionText=text(out("find", "Items", ID_PROP))),
    action("is.workflow.actions.conditional", GroupingIdentifier=U["if"], WFControlFlowMode=0,
           WFCondition=4,
           WFInput={"Type": "Variable", "Variable": attach(out("foundid", "Found ID"))},
           WFConditionalActionString=text(out("pid", "Project ID"))),
    action(BUNDLE + ".TAIAddHeading", UUID=U["heading"], ShowWhenRun=False,
           AppIntentDescriptor={"AppIntentIdentifier": "TAIAddHeading", "BundleIdentifier": BUNDLE,
                                "Name": "Things", "TeamIdentifier": TEAM},
           title=text(out("title", "Heading Title")),
           project=attach(out("find", "Items"))),
    respond("OK"),
    otherwise("if"),
    respond("ERROR: project not found"),
    end_if("if", "endif"),
    otherwise("iftitle"),
    respond(MISSING),
    end_if("iftitle", "endiftitle"),
    otherwise("ifpid"),
    respond(MISSING),
    end_if("ifpid", "endifpid"),
]

workflow = {
    "WFWorkflowMinimumClientVersion": 900,
    "WFWorkflowMinimumClientVersionString": "900",
    "WFWorkflowClientVersion": "2607.0.2",
    "WFWorkflowIcon": {"WFWorkflowIconStartColor": 463140863, "WFWorkflowIconGlyphNumber": 59511},
    "WFWorkflowImportQuestions": [],
    "WFWorkflowTypes": [],
    "WFQuickActionSurfaces": [],
    "WFWorkflowHasShortcutInputVariables": True,
    "WFWorkflowInputContentItemClasses": ["WFGenericFileContentItem", "WFStringContentItem",
                                          "WFDictionaryContentItem"],
    "WFWorkflowOutputContentItemClasses": ["WFStringContentItem"],
    "WFWorkflowActions": actions,
}

with open(sys.argv[1], "wb") as f:
    plistlib.dump(workflow, f, fmt=plistlib.FMT_BINARY)
