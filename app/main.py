"""makase-todo: one page of to-dos, served by FastAPI and held in memory."""

from __future__ import annotations

import html
from dataclasses import dataclass
from typing import Annotated

from fastapi import Body, Cookie, FastAPI, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, Response

app = FastAPI(title="makase-todo")


@dataclass
class Todo:
    """One to-do. The *Done* button beside it sets ``done``."""

    id: int
    title: str
    done: bool = False


STARTERS = (
    ("Buy milk", True),
    ("Water the plants", False),
    ("Call the dentist", False),
    ("Read a chapter of a book", False),
    ("Take out the recycling", False),
)
"""The to-dos the page opens with, as ``(title, done)``, so a fresh start shows a populated
list with one already done."""

todos: list[Todo] = []
"""Every to-do, in the order added. Nothing survives a restart."""

VIEWS = ("all", "active", "done")
"""The views the filter row offers, in the order the links appear."""


def reset() -> None:
    """Put the list back to the starters. Runs at import, and before each test."""
    todos.clear()
    for title, done in STARTERS:
        add(title).done = done


def add(title: str) -> Todo:
    """Append a to-do with the next free id."""
    todo = Todo(id=max((one.id for one in todos), default=0) + 1, title=title)
    todos.append(todo)
    return todo


def remaining() -> str:
    """How many to-dos are not done yet, as a line for the page."""
    left = sum(1 for todo in todos if not todo.done)
    if left == 0:
        return "Nothing left"
    return f"{left} left"


def _chosen_view(show: str | None, cookie: str | None) -> str:
    """The view to draw: a valid ``show`` query wins, then a valid ``show`` cookie, else All."""
    if show in VIEWS:
        return show
    if cookie in VIEWS:
        return cookie
    return "all"


def item(todo: Todo, editing_id: int | None = None, view: str = "all") -> str:
    """One to-do's list item: its escaped title as a clickable line that toggles done,
    struck through once it is done, with *Edit* and a cross icon delete button beside it,
    or, when ``editing_id`` is its id, an inline form with *Save* and *Cancel* for changing
    the title. The delete form is a sibling of the toggle form, never inside it, so clicking
    the cross icon cannot also toggle the item. The grip handle and ``draggable`` appear only
    in the All view, because reordering posts the full list."""
    title = html.escape(todo.title)
    grip = (
        '<span class="grip" aria-hidden="true">&#8942;&#8942;</span>' if view == "all" else ""
    )
    draggable = ' draggable="true"' if view == "all" else ""
    delete = (
        f'<form class="delete" method="post" action="/todos/{todo.id}/delete">'
        f'<button class="del-btn" type="submit" aria-label="Delete {title}">'
        '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor"'
        ' stroke-width="2" stroke-linecap="round" aria-hidden="true">'
        '<path d="M4 4l8 8M12 4l-8 8"/></svg>'
        "</button></form>"
    )
    if todo.id == editing_id:
        return (
            f'      <li class="todo editing" data-id="{todo.id}">'
            f"{grip}"
            f'<form class="edit" method="post" action="/todos/{todo.id}/title">'
            f'<input class="inp" name="title" value="{html.escape(todo.title)}" aria-label="Title">'
            '<button class="btn" type="submit">Save</button>'
            '<a class="cancel" href="/">Cancel</a>'
            f"</form> {delete}</li>"
        )
    label = f"<s>{title}</s>" if todo.done else title
    state = " done" if todo.done else ""
    check = "&#10003;" if todo.done else ""
    edit = f'<a class="edit" href="/?edit={todo.id}">Edit</a>'
    return (
        f'      <li class="todo{state}" data-id="{todo.id}"{draggable}>'
        f"{grip}"
        f'<form class="toggle" method="post" action="/todos/{todo.id}/toggle">'
        f'<button class="line" type="submit">'
        f'<span class="chk" aria-hidden="true">{check}</span>'
        f'<span class="title">{label}</span>'
        f"</button>"
        f"</form> {edit} {delete}</li>"
    )


def _filter_row(view: str) -> str:
    """The All / Active / Done links, with the current view marked as the page."""
    parts = []
    for name in VIEWS:
        current = ' aria-current="page"' if name == view else ""
        parts.append(f'<a href="/?show={name}"{current}>{name.capitalize()}</a>')
    return f'<nav class="filters" aria-label="Show">{"".join(parts)}</nav>'


def render(editing_id: int | None = None, view: str = "all") -> str:
    """The whole page, as one HTML string, in the view named by ``view``, with the to-do whose
    id is ``editing_id`` open for inline editing."""
    if view == "active":
        shown = [todo for todo in todos if not todo.done]
    elif view == "done":
        shown = [todo for todo in todos if todo.done]
    else:
        shown = list(todos)
    if shown:
        items = "\n".join(item(todo, editing_id, view) for todo in shown)
        list_html = f'    <ul class="list">\n{items}\n    </ul>'
    else:
        empty = {
            "all": "No to-dos",
            "active": "No active to-dos",
            "done": "No done to-dos",
        }[view]
        list_html = f'    <p class="empty">{empty}</p>'
    drag_script = """
  <script>
    (() => {
      const list = document.querySelector('ul.list');
      if (!list) return;
      let dragged = null;

      list.addEventListener('dragstart', (event) => {
        dragged = event.target.closest('li.todo');
        if (!dragged) return;
        event.dataTransfer.effectAllowed = 'move';
        event.dataTransfer.setData('text/plain', dragged.dataset.id);
        dragged.classList.add('dragging');
      });

      list.addEventListener('dragover', (event) => {
        event.preventDefault();
        const over = event.target.closest('li.todo');
        if (!dragged || !over || over === dragged) return;
        const box = over.getBoundingClientRect();
        const after = event.clientY > box.top + box.height / 2;
        list.insertBefore(dragged, after ? over.nextSibling : over);
      });

      list.addEventListener('drop', (event) => {
        event.preventDefault();
      });

      list.addEventListener('dragend', () => {
        if (!dragged) return;
        dragged.classList.remove('dragging');
        const ids = Array.from(list.querySelectorAll('li.todo')).map((row) => Number(row.dataset.id));
        fetch('/todos/reorder', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({ids}),
        });
        dragged = null;
      });
    })();
  </script>
"""
    if view != "all":
        drag_script = ""
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>To-dos</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{
      font-family: system-ui, sans-serif;
      font-size: 13px;
      line-height: 1.35;
      background: #f4f4f5;
      color: #111111;
      margin: 0;
      padding: 10px 12px;
    }}
    main.card {{
      max-width: 440px;
      margin: 0 auto;
      background: #ffffff;
      border: 1px solid #e4e4e7;
      border-radius: 10px;
      padding: 10px 12px;
      box-shadow: 0 1px 3px rgba(0, 0, 0, 0.06);
    }}
    header.head {{
      display: flex;
      align-items: baseline;
      justify-content: space-between;
      margin-bottom: 8px;
    }}
    h1 {{ font-size: 16px; margin: 0; font-weight: 600; }}
    p.remaining {{ margin: 0; font-size: 12px; color: #71717a; }}
    nav.filters {{
      display: flex;
      gap: 6px;
      margin-bottom: 8px;
    }}
    nav.filters a {{
      font-size: 11px;
      padding: 2px 8px;
      border-radius: 999px;
      color: #71717a;
      text-decoration: none;
    }}
    nav.filters a:hover {{ background: #f4f4f5; color: #111111; }}
    nav.filters a[aria-current="page"] {{ background: #18181b; color: #ffffff; }}
    p.empty {{ margin: 0 0 8px; padding: 4px 6px; font-size: 12px; color: #71717a; }}
    ul.list {{ list-style: none; margin: 0 0 8px; padding: 0; }}
    li.todo {{
      display: flex;
      align-items: center;
      gap: 8px;
      padding: 4px 6px;
      border-radius: 6px;
    }}
    li.todo:hover {{ background: #f4f4f5; }}
    .grip {{
      color: #a1a1aa;
      font-size: 12px;
      letter-spacing: -1px;
      cursor: grab;
      user-select: none;
      flex-shrink: 0;
    }}
    li.todo.dragging {{ opacity: 0.5; }}
    form.toggle {{ flex: 1; min-width: 0; }}
    button.line {{
      display: flex;
      align-items: center;
      gap: 8px;
      width: 100%;
      background: none;
      border: none;
      padding: 0;
      font: inherit;
      color: inherit;
      cursor: pointer;
      text-align: left;
    }}
    span.chk {{
      width: 14px;
      height: 14px;
      border-radius: 4px;
      border: 1.5px solid #a1a1aa;
      flex-shrink: 0;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      font-size: 10px;
    }}
    li.done span.chk {{
      background: #18181b;
      border-color: #18181b;
      color: #ffffff;
    }}
    span.title {{
      flex: 1;
      min-width: 0;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }}
    li.done span.title {{ text-decoration: line-through; color: #71717a; }}
    a.edit, a.cancel {{ font-size: 11px; color: #71717a; }}
    a.edit:hover, a.cancel:hover {{ color: #111111; }}
    form.delete {{ display: inline-flex; }}
    button.del-btn {{
      background: transparent;
      border: 1px solid transparent;
      border-radius: 4px;
      color: #71717a;
      cursor: pointer;
      padding: 2px;
      display: inline-flex;
      align-items: center;
      justify-content: center;
    }}
    button.del-btn:hover {{ color: #b91c1c; background: #fef2f2; border-color: #fecaca; }}
    form.add {{ display: flex; gap: 6px; }}
    input.inp {{
      flex: 1;
      min-width: 0;
      padding: 5px 8px;
      border: 1px solid #d4d4d8;
      border-radius: 6px;
      font-size: 12px;
      font-family: inherit;
      background: #ffffff;
      color: #111111;
    }}
    button.btn {{
      padding: 5px 10px;
      border: none;
      border-radius: 6px;
      background: #18181b;
      color: #ffffff;
      font-size: 12px;
      font-weight: 500;
      font-family: inherit;
      cursor: pointer;
    }}
    form.edit {{ display: flex; align-items: center; gap: 6px; flex: 1; min-width: 0; }}
    @media (prefers-color-scheme: dark) {{
      body {{ background: #09090b; color: #f4f4f5; }}
      main.card {{ background: #18181b; border-color: #27272a; box-shadow: none; }}
      p.remaining, p.empty, li.done span.title, a.edit, a.cancel, button.del-btn {{ color: #a1a1aa; }}
      li.todo:hover {{ background: #27272a; }}
      nav.filters a {{ color: #a1a1aa; }}
      nav.filters a:hover {{ background: #27272a; color: #f4f4f5; }}
      nav.filters a[aria-current="page"] {{ background: #f4f4f5; color: #18181b; }}
      .grip {{ color: #71717a; }}
      span.chk {{ border-color: #52525b; }}
      li.done span.chk {{ background: #f4f4f5; border-color: #f4f4f5; color: #18181b; }}
      a.edit:hover, a.cancel:hover {{ color: #f4f4f5; }}
      button.del-btn:hover {{ color: #fca5a5; background: #2a1414; border-color: #7f1d1d; }}
      input.inp {{ background: #27272a; border-color: #3f3f46; color: #f4f4f5; }}
      button.btn {{ background: #f4f4f5; color: #18181b; }}
    }}
  </style>
</head>
<body>
  <main class="card">
    <header class="head">
      <h1>To-dos</h1>
      <p class="remaining">{remaining()}</p>
    </header>
    {_filter_row(view)}
{list_html}
    <form class="add" method="post" action="/todos">
      <input class="inp" name="title" placeholder="What needs doing?" aria-label="New to-do">
      <button class="btn" type="submit">Add</button>
    </form>
  </main>{drag_script}
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
def page(
    edit: str | None = None,
    show: str | None = None,
    show_cookie: Annotated[str | None, Cookie(alias="show")] = None,
) -> Response:
    """The to-do page, in the view named by ``show`` (a valid query value, then a valid cookie,
    else All), with the to-do named by ``edit`` open for inline editing when it exists. A valid
    ``show`` query is remembered in the ``show`` cookie so every later visit keeps the view."""
    view = _chosen_view(show, show_cookie)
    editing_id: int | None = None
    if edit is not None:
        try:
            candidate = int(edit)
        except ValueError:
            candidate = None
        if candidate is not None and any(todo.id == candidate for todo in todos):
            editing_id = candidate
    response = HTMLResponse(render(editing_id, view))
    if show in VIEWS:
        response.set_cookie("show", show, path="/")
    return response


@app.post("/todos")
def create(title: Annotated[str, Form()] = "") -> RedirectResponse:
    """Add a to-do from the form, then send the browser back to the page.

    A blank title is ignored rather than refused, so the page simply reloads unchanged.
    """
    cleaned = title.strip()
    if cleaned:
        add(cleaned)
    return RedirectResponse("/", status_code=303)


@app.post("/todos/{todo_id}/toggle")
def toggle(todo_id: int) -> RedirectResponse:
    """Flip one to-do between done and undone, then send the browser back to the page. An
    unknown id is 404."""
    todo = next((one for one in todos if one.id == todo_id), None)
    if todo is None:
        raise HTTPException(status_code=404, detail="There is no such to-do.")
    todo.done = not todo.done
    return RedirectResponse("/", status_code=303)


@app.post("/todos/{todo_id}/delete")
def delete_todo(todo_id: int) -> RedirectResponse:
    """Remove one to-do from the list, then send the browser back to the page. An unknown id
    is 404, and nothing else in the list moves."""
    todo = next((one for one in todos if one.id == todo_id), None)
    if todo is None:
        raise HTTPException(status_code=404, detail="There is no such to-do.")
    todos.remove(todo)
    return RedirectResponse("/", status_code=303)


@app.post("/todos/{todo_id}/title")
def edit_title(todo_id: int, title: Annotated[str, Form()] = "") -> RedirectResponse:
    """Change one to-do's title from the inline form, then send the browser back to the page.

    A blank title is ignored rather than refused, like adding. An unknown id is 404.
    """
    todo = next((one for one in todos if one.id == todo_id), None)
    if todo is None:
        raise HTTPException(status_code=404, detail="There is no such to-do.")
    cleaned = title.strip()
    if cleaned:
        todo.title = cleaned
    return RedirectResponse("/", status_code=303)


@app.post("/todos/reorder")
def reorder(ids: Annotated[list[int], Body(embed=True)]) -> dict[str, bool]:
    """Replace the list order with the posted sequence of every to-do id. A payload that is
    not a permutation of the current ids is 400 and leaves the list unchanged."""
    current_ids = [todo.id for todo in todos]
    if (
        len(ids) != len(current_ids)
        or len(set(ids)) != len(ids)
        or set(ids) != set(current_ids)
    ):
        raise HTTPException(status_code=400, detail="The order must list every to-do once.")
    by_id = {todo.id: todo for todo in todos}
    todos[:] = [by_id[todo_id] for todo_id in ids]
    return {"ok": True}


reset()
