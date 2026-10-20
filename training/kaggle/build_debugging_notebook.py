"""Build the standalone French two-T4 Debugging training notebook."""
import json
from pathlib import Path
import textwrap

import nbformat

ROOT = Path(__file__).resolve().parents[2]


def launch_command(python, config):
    return [python, '-m', 'torch.distributed.run', '--standalone', '--nnodes=1',
            '--nproc_per_node=2', '--module', 'training.kaggle.train_debugging_ddp', '--config', config]


def build_notebook():
    nb = nbformat.v4.new_notebook()
    nb.metadata = {'kernelspec': {'display_name': 'Python 3', 'language': 'python', 'name': 'python3'},
                   'language_info': {'name': 'python'},
                   'kaggle': {'isInternetEnabled': True, 'isGpuEnabled': True, 'language': 'python'}}
    nb.cells = [nbformat.v4.new_markdown_cell('''# Forge — Debugging QLoRA sur 2 × T4

**Ce notebook lance réellement le fine-tuning**, sur Debugging uniquement : 756 Train et 31 Validation. Test n'est pas lu. Un seul modèle Qwen et un seul adapter partagé, entraîné d'abord pour Debugging. Les données actuelles sont acceptées par l'utilisateur pour cette expérience, sans nouvelle revue sémantique ni garantie de correction.

## Avant de lancer
1. Dans Settings : **GPU T4 ×2** et **Internet activé**.
2. Ajoutez votre Dataset privé **Forge Debugging Training**, contenant le ZIP original `debugging-training-ready.zip` (les fichiers extraits sont aussi acceptés).
3. Pour reprendre : ajoutez également les **Outputs de votre dernière version terminée avec succès** de ce notebook comme Input. N'ajoutez que vos propres checkpoints de confiance : les états PyTorch ne sont pas des fichiers à charger depuis une source inconnue.
4. Choisissez **Save Version → Save & Run All**, GPU activé. Le calcul s'exécute chez Kaggle, même si votre PC est éteint. Ne faites pas Run All dans une autre session en parallèle.

Le premier lancement télécharge environ 14,2 GiB de poids, puis prépare les données et démarre automatiquement deux processus DDP. Aucun compte Hugging Face, token ni service de sauvegarde externe n'est nécessaire (le modèle public est téléchargé depuis Hugging Face).

## Sauvegarde : limites importantes
- Checkpoint **complet** après la première mise à jour, toutes les 10 mises à jour et en fin d'epoch/arrêt contrôlé. L'intervalle est en étapes, **pas une garantie de 5 minutes**.
- États optimizer, scheduler, scaler FP16, RNG des deux rangs, Trainer et adapter conservés. Un manifeste SHA256 marque un checkpoint complet ; la reprise refuse les fichiers modifiés/incomplets ou une expérience différente.
- Arrêt contrôlé après **9 heures depuis la première cellule**, pour laisser une marge avant la limite Kaggle. Le callback ne peut intervenir qu'entre étapes ; il ne peut pas sauver un processus tué brutalement.
- Les sauvegardes locales ne deviennent des **Outputs réutilisables** qu'une fois la version Kaggle terminée et enregistrée. Aucune garantie de zéro perte en cas de crash/annulation/timeout de Kaggle. N'attendez pas la coupure forcée.
- La mémoire et la reprise DDP n'ont pas encore été validées sur vos deux GPUs. Les tests locaux du projet couvrent le code et les données, pas une exécution GPU réelle.
''')]

    def code(stage, source):
        cell = nbformat.v4.new_code_cell(textwrap.dedent(source).strip() + '\n')
        cell.metadata['forge_stage'] = stage
        nb.cells.append(cell)

    hashes = json.loads((ROOT / 'docs/pre-finetuning-profile-overlap-20261013/profile.json').read_text(encoding='utf-8'))['tokenizer']['files']
    code('configuration', '''
        # 1 — Configuration. Exécuter dans une session neuve.
        import os, sys, time, json
        from pathlib import Path
        NOTEBOOK_STARTED = time.time()
        os.environ['CUDA_VISIBLE_DEVICES'] = '0,1'
        os.environ['USE_TF'] = '0'
        os.environ['TOKENIZERS_PARALLELISM'] = 'false'
        os.environ['NCCL_P2P_DISABLE'] = '1'
        os.environ['NCCL_IB_DISABLE'] = '1'
        os.environ['TORCH_NCCL_ASYNC_ERROR_HANDLING'] = '1'
        MODEL_ID = 'Qwen/Qwen2.5-Coder-7B-Instruct'
        REVISION = 'c03e6d358207e414f1eca0bb1891e29f1db0e242'
        EPOCHS = 1                         # Première expérience ; pas 3 epochs automatiques.
        LEARNING_RATE = 1e-4
        SESSION_BUDGET_SECONDS = 9 * 3600
        AUTO_RESUME = True
        INPUT_ROOT = Path('/kaggle/input')
        OUTPUT = Path('/kaggle/working/forge-debugging')
        CACHE = Path('/tmp/forge-qwen-cache')  # Pas de poids 14 Go dans les Outputs.
        TOKENIZER_DIR = Path('/tmp/forge-qwen-tokenizer')
        OUTPUT.mkdir(parents=True, exist_ok=True)
        CACHE.mkdir(parents=True, exist_ok=True)
        print('Debugging uniquement — QLoRA DDP, deux GPUs, sauvegarde Kaggle uniquement.')
    ''')
    nb.cells[-1].source += '\nTOKENIZER_HASHES = ' + repr(hashes) + '\n'

    code('installation', '''
        # 2 — Installer les versions de votre environnement validé, sans remplacer Torch.
        import subprocess
        import importlib.metadata as metadata
        torch_version = metadata.version('torch')
        if '+cu' not in torch_version:
            raise RuntimeError('Sélectionnez GPU T4 x2 avant de lancer cette version.')
        constraints = Path('/tmp/forge-torch-constraints.txt')
        constraints.write_text('torch==' + torch_version + '\\n', encoding='utf-8')
        packages = [
            'transformers==5.16.1', 'tokenizers==0.23.1', 'peft==0.20.0',
            'accelerate==1.14.0', 'bitsandbytes==0.50.2',
            'huggingface_hub==1.29.0', 'safetensors==0.8.0',
        ]
        subprocess.check_call([sys.executable, '-m', 'pip', 'install',
                               '--constraint', str(constraints), *packages])
        if metadata.version('torch') != torch_version:
            raise RuntimeError('Torch a changé : abandon de cette exécution.')
        gpu_lines = subprocess.check_output([
            'nvidia-smi', '--query-gpu=name,memory.total', '--format=csv,noheader'
        ], text=True).strip().splitlines()
        if len(gpu_lines) != 2:
            raise RuntimeError('Deux GPUs requis. Settings → GPU T4 x2.')
        print('GPUs physiques :', gpu_lines)
    ''')

    modules = {name: (ROOT / name).read_text(encoding='utf-8') for name in (
        'training/eligibility.py', 'training/training_format.py',
        'training/kaggle/debugging_data.py', 'training/kaggle/debugging_checkpoint.py',
        'training/kaggle/train_debugging_ddp.py')}
    modules['training/resource_probe.py'] = (ROOT / 'training/resource_probe.py').read_text(encoding='utf-8')
    modules['training/resource_metrics_runtime.py'] = (ROOT / 'backend/app/resource_metrics.py').read_text(encoding='utf-8')
    source = '''
        # 3 — Matérialiser les modules embarqués (aucun dépôt local requis).
        import os, sys, json
        from pathlib import Path
        CODE_DIR = Path(os.environ.get('FORGE_CODE_DIR', '/tmp/forge-debugging-code'))
        CODE_DIR.mkdir(parents=True, exist_ok=True)
        EMBEDDED = __EMBEDDED__
        for relative, content in EMBEDDED.items():
            destination = CODE_DIR / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(content, encoding='utf-8')
        for relative in ('training/__init__.py', 'training/kaggle/__init__.py'):
            (CODE_DIR / relative).write_text('', encoding='utf-8')
        sys.path.insert(0, str(CODE_DIR))
        print('Modules autonomes préparés :', CODE_DIR)
    '''
    code('sources', source.replace('__EMBEDDED__', repr(modules)))

    code('preparation', '''
        # 4 — Vérifier Train/Validation, télécharger le modèle, préparer les labels et la reprise.
        import gc, hashlib, shutil, platform
        from huggingface_hub import HfApi, snapshot_download
        from training.kaggle.debugging_data import discover_source, load_rows, encode_rows, SPLIT_HASHES
        from training.kaggle.debugging_checkpoint import write_json, find_resume, restore_checkpoint
        from training.kaggle.train_debugging_ddp import experiment_binding
        from training.training_format import load_pinned_tokenizer

        source = discover_source(INPUT_ROOT)
        rows = load_rows(source)
        print('Données vérifiées :', {key: len(value) for key, value in rows.items()})
        info = HfApi().model_info(MODEL_ID, revision=REVISION, files_metadata=True)
        if info.sha != REVISION:
            raise ValueError('Révision du modèle différente.')
        files = [f for f in info.siblings if '/' not in f.rfilename and
                 f.rfilename.endswith(('.safetensors', '.json', '.txt', '.model'))]
        if not files or any(f.size is None for f in files):
            raise ValueError('Métadonnées de téléchargement incomplètes.')
        cached = CACHE / ('models--' + MODEL_ID.replace('/', '--')) / 'snapshots' / REVISION
        needed = sum(f.size for f in files if not (cached / f.rfilename).is_file()
                     or (cached / f.rfilename).stat().st_size != f.size)
        if shutil.disk_usage(CACHE).free < needed + 2 * 2**30:
            raise RuntimeError('Espace disque insuffisant pour les poids + marge de 2 GiB.')
        model_dir = snapshot_download(MODEL_ID, revision=REVISION, cache_dir=str(CACHE),
                                      allow_patterns=[f.rfilename for f in files])
        TOKENIZER_DIR.mkdir(parents=True, exist_ok=True)
        for name in TOKENIZER_HASHES:
            shutil.copyfile(Path(model_dir) / name, TOKENIZER_DIR / name)
        tokenizer = load_pinned_tokenizer(TOKENIZER_DIR, TOKENIZER_HASHES)
        encoded = encode_rows(rows, tokenizer)
        prepared = OUTPUT / 'prepared'
        prepared.mkdir(exist_ok=True)
        prepared_paths = {}
        for split, values in encoded.items():
            destination = prepared / (split + '.json')
            write_json(destination, values)
            prepared_paths[split] = str(destination)

        versions = {name: metadata.version(name) for name in (
            'torch','transformers','tokenizers','peft','accelerate','bitsandbytes',
            'huggingface_hub','safetensors')}
        code_hashes = {name: hashlib.sha256(content.encode()).hexdigest()
                       for name, content in EMBEDDED.items()}
        experiment = {
            'model_id': MODEL_ID, 'model_revision': REVISION,
            'epochs': EPOCHS, 'learning_rate': LEARNING_RATE, 'seed': 42,
            'source_hashes': SPLIT_HASHES, 'tokenizer_hashes': TOKENIZER_HASHES,
            'encoded_hashes': {split: experiment_binding(values) for split, values in encoded.items()},
            'code_hashes': code_hashes, 'packages': versions, 'python': platform.python_version(),
            'world_size': 2, 'gpu_names': gpu_lines, 'max_tokens': 2048,
            'data_policy': 'Current data accepted by user for experiment; not semantic approval',
        }
        binding = experiment_binding(experiment)
        previous_config = OUTPUT / 'configuration.json'
        if previous_config.exists():
            old = json.loads(previous_config.read_text(encoding='utf-8'))
            if experiment_binding(old['experiment']) != binding:
                raise RuntimeError('Outputs existants pour une autre expérience : utilisez une nouvelle session.')
        resume = find_resume([OUTPUT, INPUT_ROOT], binding) if AUTO_RESUME else None
        if resume:
            source_resume = resume
            state = json.loads((source_resume / 'trainer_state.json').read_text(encoding='utf-8'))
            best = state.get('best_model_checkpoint')
            if best:
                if Path(best).parent != OUTPUT:
                    raise ValueError('Chemin best checkpoint incompatible avec ce notebook.')
                restore_checkpoint(source_resume.parent / Path(best).name, OUTPUT, binding)
            resume = restore_checkpoint(source_resume, OUTPUT, binding)
            print('Reprise complète depuis :', resume)
        else:
            print('Nouvelle expérience : aucun checkpoint compatible attaché.')
        config = {
            'experiment': experiment, 'model_dir': model_dir, 'tokenizer_dir': str(TOKENIZER_DIR),
            'tokenizer_hashes': TOKENIZER_HASHES, 'prepared': prepared_paths,
            'output': str(OUTPUT), 'resume': str(resume) if resume else None,
            'notebook_started': NOTEBOOK_STARTED, 'session_budget_seconds': SESSION_BUDGET_SECONDS,
        }
        CONFIG_PATH = OUTPUT / 'configuration.json'
        write_json(CONFIG_PATH, config)
        write_json(OUTPUT / 'data-report.json', {
            'counts': {split: len(values) for split, values in encoded.items()},
            'test_read': False, 'binding': binding, 'truncation': False,
            'semantic_quality_verified': False,
        })
        del tokenizer, encoded, rows
        gc.collect()
    ''')

    launch = '''
        # 5 — Démarrer réellement le fine-tuning sur les DEUX GPUs.
        # Une erreur d'entraînement reste visible dans launch-result.json et les logs.
        # La cellule de résultats peut ainsi finir et Kaggle peut conserver les fichiers existants.
        import signal, threading, subprocess
        from training.kaggle.debugging_checkpoint import write_json
        command = __COMMAND__
        command[0] = sys.executable
        command[-1] = str(CONFIG_PATH)
        environment = os.environ.copy()
        environment['PYTHONPATH'] = str(CODE_DIR) + os.pathsep + environment.get('PYTHONPATH', '')
        environment['PYTHONUNBUFFERED'] = '1'
        if time.time() - NOTEBOOK_STARTED >= SESSION_BUDGET_SECONDS:
            launch_result = {'status': 'deadline_before_launch', 'training_started': False}
        else:
            print('Commande :', command, flush=True)
            process = subprocess.Popen(command, cwd=CODE_DIR, env=environment,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1,
                start_new_session=True)
            watchdog_fired = threading.Event()
            def terminate_group():
                watchdog_fired.set()
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
            # Dernier recours : le callback arrête à 9 h ; ce garde-fou termine à 9 h 30.
            remaining = max(1, NOTEBOOK_STARTED + SESSION_BUDGET_SECONDS + 1800 - time.time())
            watchdog = threading.Timer(remaining, terminate_group)
            watchdog.start()
            try:
                with (OUTPUT / 'training.log').open('a', encoding='utf-8') as logfile:
                    for line in process.stdout:
                        print(line, end='', flush=True)
                        logfile.write(line)
                        logfile.flush()
                returncode = process.wait()
                launch_result = {'status': 'completed' if returncode == 0 else 'FAILED',
                                 'returncode': returncode, 'training_started': True,
                                 'watchdog_fired': watchdog_fired.is_set()}
            except KeyboardInterrupt:
                terminate_group()
                try:
                    process.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()
                launch_result = {'status': 'CANCELLED', 'training_started': True}
            finally:
                watchdog.cancel()
                process.stdout.close()
        write_json(OUTPUT / 'launch-result.json', launch_result)
        print(json.dumps(launch_result, indent=2))
        if launch_result['status'] != 'completed':
            print('ATTENTION : entraînement non terminé. Consultez training.log et les checkpoints complets.')
    '''
    code('launch', launch.replace('__COMMAND__', repr(launch_command('__PYTHON__', '__CONFIG__'))))
    code('results', '''
        # 6 — Résultats et fichiers conservés dans les Outputs de cette version.
        from IPython.display import display, FileLink
        for name in ('launch-result.json','training-result.json','data-report.json',
                     'initial-validation.json','rank-0.json','rank-1.json'):
            path = OUTPUT / name
            if path.exists():
                print('\\n' + name)
                print(path.read_text(encoding='utf-8'))
                display(FileLink(str(path)))
        complete = sorted(OUTPUT.glob('checkpoint-*/complete.json'))
        print('\\nCheckpoints complets :', [p.parent.name for p in complete])
        print('Adapter sélectionné :', OUTPUT / 'best-adapter')
        print('Attendez la fin réussie de Save & Run All, puis vérifiez les Outputs de la version.')
        print('Pour reprendre : ajoutez CES Outputs comme Input à la prochaine session ; AUTO_RESUME=True.')
        print('Même notebook/versions/configuration requis. Ne confondez pas adaptation et correction prouvée.')
    ''')
    return nb


if __name__ == '__main__':
    target = Path(__file__).with_name('Forge-Debugging-QLoRA-2GPU.ipynb')
    notebook = build_notebook()
    nbformat.validate(notebook)
    with target.open('w', encoding='utf-8') as stream:
        nbformat.write(notebook, stream)
    print(target.resolve())
