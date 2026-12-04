"""buildRequires/crossRequires keep declaration order.

Python 2 handed these lists back in set hash order, and Python 3 randomises
str hashes per process, so the order would change from run to run. The order
is chosen now: a class's own list in declaration order, then what it inherits
from superclasses, first occurrence wins. clearBuildReqs(pkgs) keeps the
order of what remains."""
from conary.build import packagerecipe, recipe

# enough names that a set() round trip cannot keep this order by chance
NAMES = ['pkg%02d:devel' % i for i in (17, 3, 11, 5, 19, 1, 13, 7, 2, 15,
                                       9, 4, 18, 6, 12, 8, 16, 10, 14, 0)]


class _Cfg:
    defaultMacros = []


def test_includeSuperClassBuildReqs_keeps_declaration_order():
    class Base(recipe.Recipe):
        name = 'base'
        buildRequires = NAMES[:10]
        crossRequires = NAMES[:10]

    class Child(Base):
        name = 'child'
        buildRequires = NAMES[10:] + [NAMES[0]]
        crossRequires = NAMES[10:]

    r = Child(_Cfg())
    assert r.buildRequires == NAMES[10:] + NAMES[:10]
    assert r.crossRequires == NAMES[10:] + NAMES[:10]


def test_includeSuperClassBuildReqs_dedups_and_ignores_missing():
    class Base(recipe.Recipe):
        name = 'base'
        buildRequires = ['b', 'a']

    class Child(Base):
        name = 'child'
        buildRequires = ['a', 'c']

    assert Child(_Cfg()).buildRequires == ['a', 'c', 'b']


def _recipeModule(source):
    """Run recipe source the way loadrecipe does: PackageRecipe and
    __localImportModules in the module globals, which _clearReqs uses to find
    the frame that is creating the recipe class."""
    ns = {'PackageRecipe': recipe.Recipe,
          '__localImportModules': {},
          'clearBuildReqs': packagerecipe.clearBuildReqs,
          'clearCrossReqs': packagerecipe.clearCrossReqs,
          'NAMES': list(NAMES)}
    exec(compile(source, '<recipe>', 'exec'), ns)
    return ns


def test_clearBuildReqs_with_packages_keeps_order_of_the_rest():
    # clearBuildReqs() in a class body edits the classes already defined in
    # the module (the loaded superclass), not the class being defined.
    ns = _recipeModule(
        "class Base(PackageRecipe):\n"
        "    buildRequires = list(NAMES)\n"
        "class Child(Base):\n"
        "    clearBuildReqs(NAMES[3], NAMES[8], 'not:there')\n")
    expected = [x for x in NAMES if x not in (NAMES[3], NAMES[8])]
    assert ns['Base'].buildRequires == expected


def test_clearCrossReqs_with_packages_keeps_order_of_the_rest():
    ns = _recipeModule(
        "class Base(PackageRecipe):\n"
        "    crossRequires = list(NAMES)\n"
        "class Child(Base):\n"
        "    clearCrossReqs(NAMES[0], NAMES[19])\n")
    expected = [x for x in NAMES if x not in (NAMES[0], NAMES[19])]
    assert ns['Base'].crossRequires == expected


def test_clearBuildReqs_without_packages_clears_everything():
    ns = _recipeModule(
        "class Base(PackageRecipe):\n"
        "    buildRequires = list(NAMES)\n"
        "class Child(Base):\n"
        "    clearBuildReqs()\n")
    assert ns['Base'].buildRequires == []
