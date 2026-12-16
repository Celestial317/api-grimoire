import os

import pytest

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")


@pytest.fixture
def shop_dir():
    return os.path.join(FIXTURES, "shop")


@pytest.fixture
def shop_config_path(shop_dir):
    return os.path.join(shop_dir, "grimoire.yaml")


BOOK_SPEC = """\
openapi: 3.0.3
info: {title: shop, version: "1"}
servers: [{url: /api/v1}]
paths:
  /books:
    get:
      operationId: listBooks
      parameters:
        - {name: limit, in: query, schema: {type: integer}}
        - {name: genre, in: query, required: true, schema: {type: string}}
      responses:
        "200":
          content:
            application/json:
              schema: {$ref: "#/components/schemas/Page"}
    post:
      operationId: addBook
      requestBody:
        content:
          application/json:
            schema: {$ref: "#/components/schemas/NewBook"}
      responses: {"201": {description: ok}}
  /books/{id}:
    parameters:
      - {name: id, in: path, required: true, schema: {type: integer}}
    get:
      operationId: getBook
      deprecated: true
      responses:
        "200":
          content:
            application/json:
              schema: {$ref: "#/components/schemas/Book"}
  /admin/stats:
    get:
      operationId: stats
      tags: [admin]
      responses: {"200": {description: ok}}
components:
  schemas:
    Page:
      type: object
      properties: {items: {type: array}, total: {type: integer}}
    Book:
      type: object
      properties: {id: {type: integer, readOnly: true}, title: {type: string}, price: {type: number}}
    NewBook:
      type: object
      required: [title, price]
      properties: {id: {type: integer, readOnly: true}, title: {type: string}, price: {type: number}, isbn: {type: string}}
"""


def write_files(root, files):
    """Create a small project from a {relative path: text} mapping."""
    for name, text in files.items():
        path = os.path.join(str(root), *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as written:
            written.write(text)
    return str(root)


@pytest.fixture
def make_project(tmp_path):
    """make_project({'web/src/a.ts': '...'}, config_text) writes the files and returns the config path."""

    def build(files, config="surfaces:\n  web:\n    spec: openapi/shop.yaml\n    apps: [web/src]\n", spec=BOOK_SPEC):
        write_files(tmp_path, {"openapi/shop.yaml": spec, "grimoire.yaml": config, **files})
        return os.path.join(str(tmp_path), "grimoire.yaml")

    return build
