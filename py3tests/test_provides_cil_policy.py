"""Provides._addCILPolicyProvides reads a mono policy .config file: it
provides the old version and hands the new version to Requires.  The
Element.getchildren() call it used is gone from Python 3.9, and a bare except
hid the AttributeError."""
import types

from conary.build import packagepolicy
from conary.deps import deps

POLICY = '''<configuration>
   <runtime>
      <assemblyBinding xmlns="urn:schemas-microsoft-com:asm.v1">
       <dependentAssembly>
         <assemblyIdentity name="art-sharp" publicKeyToken="35e10195dab3c99f" />
         <bindingRedirect oldVersion="2.4.0.0" newVersion="2.8.0.0"/>
       </dependentAssembly>
      </assemblyBinding>
   </runtime>
</configuration>
'''


def _provides(tmp_path):
    path = '/usr/lib/mono/gac/policy.2.4.art-sharp/0.0.0.0__x/policy.2.4.config'
    full = tmp_path / path[1:]
    full.parent.mkdir(parents=True)
    full.write_text(POLICY)
    calls = []
    recipe = types.SimpleNamespace(
        Requires=lambda **kw: calls.append(kw))
    p = packagepolicy.Provides.__new__(packagepolicy.Provides)
    p.recipe = recipe
    pkg = types.SimpleNamespace(providesMap={})
    macros = types.SimpleNamespace(destdir=str(tmp_path))
    p._addCILPolicyProvides(path, [(pkg, None)], macros)
    return path, pkg, calls


def test_cil_policy_provides_and_requires_hand_off(tmp_path):
    path, pkg, calls = _provides(tmp_path)
    assert str(pkg.providesMap[path]) == 'CIL: art-sharp(2.4.0.0)'
    assert calls == [{'_CILPolicyProvides': {path: ('art-sharp', '2.8.0.0')}}]
    assert isinstance(pkg.providesMap[path], deps.DependencySet)
