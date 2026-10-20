export const demoFiles = [
  'src/api/users.ts',
  'src/components/Dashboard.tsx',
  'src/components/Sidebar.tsx',
  'src/services/projects.ts',
  'src/utils/format.ts',
  'src/App.tsx',
  'tests/users.test.ts',
  'tests/projects.test.ts',
  'package.json',
  'README.md',
];

export const sampleCode = `import { Router } from 'express';
import { db } from '../lib/database';
import { userSchema } from '../schemas/user';

const router = Router();

// Create a new workspace member
router.post('/users', async (req, res) => {
  try {
    const user = await db.users.create(req.body);

    return res.status(201).json({
      success: true,
      data: user,
    });
  } catch (error) {
    return res.status(500).json({
      message: 'Unable to create user',
    });
  }
});

export default router;`;
