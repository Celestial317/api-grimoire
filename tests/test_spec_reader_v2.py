from api_grimoire.spec_reader import read_spec

from conftest import write_files

SPLIT_MAIN = """\
openapi: 3.0.3
paths:
  /pets:
    $ref: 'paths/pets.yaml'
  /owners:
    post:
      operationId: addOwner
      requestBody:
        $ref: 'shared.yaml#/components/requestBodies/Owner'
      responses: {"200": {description: ok}}
"""

SPLIT_PETS = """\
get:
  operationId: listPets
  responses:
    "200":
      content:
        application/json:
          schema:
            $ref: '../shared.yaml#/components/schemas/Pet'
"""

SPLIT_SHARED = """\
components:
  requestBodies:
    Owner:
      content:
        application/json:
          schema:
            allOf:
              - $ref: '#/components/schemas/Named'
              - type: object
                required: [email]
                properties: {email: {type: string}}
  schemas:
    Named:
      type: object
      required: [name]
      properties: {name: {type: string}}
    Pet:
      type: object
      properties: {name: {type: string}, age: {type: integer}}
"""


def test_references_into_other_files_are_followed(tmp_path):
    write_files(tmp_path, {"api/main.yaml": SPLIT_MAIN, "api/paths/pets.yaml": SPLIT_PETS, "api/shared.yaml": SPLIT_SHARED})

    operations = {op.operation_id: op for op in read_spec("s", str(tmp_path / "api" / "main.yaml"))}

    assert sorted(operations) == ["addOwner", "listPets"]
    assert [f.name for f in operations["listPets"].response.fields] == ["name", "age"]


def test_all_of_merges_properties_and_required(tmp_path):
    write_files(tmp_path, {"api/main.yaml": SPLIT_MAIN, "api/paths/pets.yaml": SPLIT_PETS, "api/shared.yaml": SPLIT_SHARED})

    body = {op.operation_id: op for op in read_spec("s", str(tmp_path / "api" / "main.yaml"))}["addOwner"].body

    assert sorted((f.name, f.required) for f in body.fields) == [("email", True), ("name", True)]


def test_a_folder_of_specs_is_read_as_one_surface(tmp_path):
    write_files(tmp_path, {
        "specs/a.yaml": "openapi: 3.0.3\npaths:\n  /a:\n    get: {operationId: a}\n",
        "specs/b.json": '{"openapi": "3.0.3", "paths": {"/b": {"get": {"operationId": "b"}}}}',
        "specs/notes.yaml": "title: not a spec\n",
    })

    assert sorted(op.operation_id for op in read_spec("s", str(tmp_path / "specs"))) == ["a", "b"]


def test_one_of_bodies_are_open(tmp_path):
    spec = "openapi: 3.0.3\npaths:\n  /x:\n    post:\n      requestBody:\n        content:\n          application/json:\n            schema:\n              oneOf: [{type: object}, {type: object}]\n"
    write_files(tmp_path, {"s.yaml": spec})

    assert read_spec("s", str(tmp_path / "s.yaml"))[0].body.open is True


def test_circular_references_do_not_hang(tmp_path):
    spec = "openapi: 3.0.3\npaths:\n  /x:\n    get:\n      responses:\n        '200':\n          content:\n            application/json:\n              schema: {$ref: '#/components/schemas/Node'}\ncomponents:\n  schemas:\n    Node:\n      type: object\n      properties:\n        child: {$ref: '#/components/schemas/Node'}\n"
    write_files(tmp_path, {"s.yaml": spec})

    assert [f.name for f in read_spec("s", str(tmp_path / "s.yaml"))[0].response.fields] == ["child"]
