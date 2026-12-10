from typing import Any, Dict, List


def surface_update(surface_id: str, components: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {
        "surfaceUpdate": {
            "surfaceId": surface_id,
            "components": components,
        }
    }


def data_model_update(surface_id: str, contents: List[Dict[str, Any]], path: str = "/") -> Dict[str, Any]:
    return {
        "dataModelUpdate": {
            "surfaceId": surface_id,
            "path": path,
            "contents": contents,
        }
    }


def begin_rendering(surface_id: str, root: str = "root") -> Dict[str, Any]:
    return {
        "beginRendering": {
            "surfaceId": surface_id,
            "root": root,
        }
    }


def delete_surface(surface_id: str) -> Dict[str, Any]:
    return {"deleteSurface": {"surfaceId": surface_id}}


def build_answer_surface(
    surface_id: str,
    answer_text: str,
    citations: List[Dict[str, Any]],
    abstained: bool = False,
    warning: str | None = None,
) -> List[Dict[str, Any]]:
    components: List[Dict[str, Any]] = [
        {
            "id": "root",
            "component": {
                "Column": {
                    "children": {"explicitList": ["answer-card", "citations-card", "actions-row"]}
                }
            },
        },
        {
            "id": "answer-card",
            "component": {
                "Card": {
                    "child": "answer-col",
                }
            },
        },
        {
            "id": "answer-col",
            "component": {
                "Column": {
                    "children": {
                        "explicitList": (["warning-text", "answer-text"] if warning else ["answer-text"])
                    }
                }
            },
        },
        {
            "id": "answer-text",
            "component": {
                "Text": {
                    "text": {"path": "/answer"},
                    "usageHint": "body",
                }
            },
        },
        {
            "id": "citations-card",
            "component": {
                "Card": {
                    "child": "citations-list",
                }
            },
        },
        {
            "id": "citations-list",
            "component": {
                "List": {
                    "items": {"path": "/citations"},
                }
            },
        },
        {
            "id": "actions-row",
            "component": {
                "Row": {
                    "children": {"explicitList": ["flag-btn"]},
                }
            },
        },
        {
            "id": "flag-btn",
            "component": {
                "Button": {
                    "child": "flag-btn-label",
                    "action": {"name": "flag_answer"},
                }
            },
        },
        {
            "id": "flag-btn-label",
            "component": {
                "Text": {"text": {"literalString": "Flag Answer"}}
            },
        },
    ]

    if warning:
        components.append(
            {
                "id": "warning-text",
                "component": {
                    "Text": {
                        "text": {"path": "/warning"},
                        "usageHint": "caption",
                    }
                },
            }
        )

    data_contents = [
        {"key": "answer", "valueString": answer_text},
        {"key": "abstained", "valueBoolean": abstained},
        {"key": "citations", "valueList": citations},
    ]
    if warning:
        data_contents.append({"key": "warning", "valueString": warning})

    return [
        surface_update(surface_id, components),
        data_model_update(surface_id, data_contents),
        begin_rendering(surface_id, root="root"),
    ]
