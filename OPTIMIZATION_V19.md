# Evidence that can be reopened

This revision covers challenges 01, 03, 04, 06, 07 and 09. The acceptance bar is
a real editable deliverable and a way for a reviewer to find what supports it.

| Challenge | Change | Synthetic acceptance check |
| --- | --- | --- |
| 01 | Derive text byte or PDF page locators from the source. | A UTF-8 quote matches the archived locator; absent text is rejected. |
| 03 | Edit a native SVG display label with an exact old value and a scope proof. | The revised output is canonicalized with the edit reversed; the original graph is unchanged. |
| 04 | Index rendered apparatus parts, ports, connections, flows, and ordered steps. | All 31 IDs resolve, and deliberately removing one port ID fails the check. |
| 06 | Match evidence quotes to their cited original PDF pages. | Two citations match; a nonexistent quote fails. The slide deck is exported by PowerPoint. |
| 07 | Compare the pixels of every slide before and after a scoped edit. | The edited slide changes, the second is pixel-identical, and the wrong allowed scope fails. |
| 09 | Resolve layouts across masters and leave unspecified placeholder sizes inherited. | The output binds to the real layouts without adding explicit title font sizes, and original notes are retained. |

The checks above use only disclosed synthetic inputs. They do not establish an
official result, comparative score, or general scientific correctness.
