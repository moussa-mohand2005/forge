# Fine-tuning Debugging — Kaggle, deux T4

Importez `Forge-Debugging-QLoRA-2GPU.ipynb` dans un nouveau notebook Kaggle.

1. Ajoutez le Dataset privé **Forge Debugging Training**, contenant le ZIP original `debugging-training-ready.zip` de `datasets/training-overlap-screened-20261013`. Les fichiers extraits sont également acceptés s'ils sont identiques.
2. Activez **GPU T4 ×2** et **Internet**.
3. Lancez **Save Version → Save & Run All** avec GPU. N'exécutez pas une deuxième session interactive en parallèle. Vous pouvez ensuite éteindre votre PC.
4. Vérifiez les rapports des deux rangs et `training-result.json` dans les Outputs. Un notebook terminé ne prouve pas que l'entraînement a réussi : contrôlez aussi `launch-result.json` et `training.log`.

Le notebook télécharge le modèle public Qwen2.5-Coder-7B-Instruct à révision fixe ; aucun compte/token Hugging Face n'est demandé. Il prépare 756 exemples Train et 31 Validation, puis démarre automatiquement une epoch QLoRA. Test n'est pas utilisé. Les données sont acceptées telles quelles pour cette expérience, pas certifiées sémantiquement.

Les checkpoints contiennent adapter, optimizer, scheduler, scaler, états RNG des deux GPUs et état Trainer. Sauvegarde après la première mise à jour, toutes les dix mises à jour, en fin d'epoch et lors de l'arrêt contrôlé. Le budget de neuf heures inclut installation et téléchargement.

Pour reprendre : ajoutez les **Outputs de votre version précédente terminée** comme Input, conservez configuration et versions, et relancez Save & Run All. Le notebook sélectionne le dernier checkpoint complet compatible ; il restaure aussi l'ancien meilleur checkpoint si nécessaire. Utilisez uniquement vos propres checkpoints de confiance.

Les Outputs ne sont durables qu'une fois enregistrés par Kaggle. Une coupure brutale avant cette étape peut perdre le travail de la session ; aucune garantie de sauvegarde avant un arrêt forcé. Le fonctionnement réel sur deux T4, la mémoire avec optimizer et la reprise GPU restent à vérifier sur Kaggle. Les tests locaux ne chargent pas le modèle et ne lancent pas l'entraînement.

Génération locale du fichier : `python -m training.kaggle.build_debugging_notebook`.
