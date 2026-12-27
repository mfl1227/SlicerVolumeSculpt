set(MODULE_NAME VolumeSculpt)

set(MODULE_PYTHON_SCRIPTS
  ${MODULE_NAME}.py
  VolumeSculptLib/__init__.py
  VolumeSculptLib/geometry.py
  )

set(MODULE_PYTHON_RESOURCES
  Resources/Icons/${MODULE_NAME}.png
  )

slicerMacroBuildScriptedModule(
  NAME ${MODULE_NAME}
  SCRIPTS ${MODULE_PYTHON_SCRIPTS}
  RESOURCES ${MODULE_PYTHON_RESOURCES}
  )
