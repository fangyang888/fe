import { INestApplication } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { Test } from '@nestjs/testing';
import { getRepositoryToken } from '@nestjs/typeorm';
import request = require('supertest');
import { AuthController } from './auth.controller';
import { AuthService } from './auth.service';
import { JwtAuthGuard } from './jwt-auth.guard';
import { PermissionGuard } from './permission.guard';
import { TokenService } from './token.service';
import { WechatService } from './wechat.service';
import { UserController } from '../user/user.controller';
import { UserService } from '../user/user.service';
import { User } from '../user/user.entity';
import { Role } from '../role/role.entity';

describe('Public web registration (/api/auth/register)', () => {
  let app: INestApplication;
  let tokenService: TokenService;
  let users: Map<number, Partial<User>>;
  let nextId: number;
  const origInviteCodes = process.env.AUTH_INVITE_CODES;

  beforeAll(async () => {
    const module = await Test.createTestingModule({
      controllers: [AuthController, UserController],
      providers: [
        AuthService,
        UserService,
        JwtAuthGuard,
        PermissionGuard,
        TokenService,
        {
          provide: ConfigService,
          useValue: new ConfigService({ JWT_SECRET: 'register-test-secret-01' }),
        },
        { provide: WechatService, useValue: {} },
        { provide: getRepositoryToken(Role), useValue: { findOne: jest.fn(async () => null) } },
        {
          provide: getRepositoryToken(User),
          useValue: {
            findOne: jest.fn(async ({ where }: { where: { id?: number; username?: string } }) => {
              let found: Partial<User> | undefined;
              if (where.id !== undefined) {
                found = users.get(where.id);
              } else if (where.username !== undefined) {
                found = [...users.values()].find((u) => u.username === where.username);
              }
              if (!found) return null;
              const { password: _pw, ...profile } = found;
              return profile;
            }),
            create: jest.fn((data: Partial<User>) => ({ ...data })),
            save: jest.fn(async (data: Partial<User>) => {
              const id = data.id ?? nextId++;
              const stored = { ...data, id };
              users.set(id, stored);
              return stored;
            }),
            createQueryBuilder: () => {
              let username: string;
              const builder = {
                addSelect: () => builder,
                leftJoinAndSelect: () => builder,
                where: (_q: string, params: { username: string }) => {
                  username = params.username;
                  return builder;
                },
                getOne: async () => [...users.values()].find((u) => u.username === username) ?? null,
              };
              return builder;
            },
          },
        },
      ],
    }).compile();

    app = module.createNestApplication();
    await app.init();
    tokenService = module.get(TokenService);
  });

  beforeEach(() => {
    users = new Map();
    nextId = 10;
    delete process.env.AUTH_INVITE_CODES;
  });

  afterAll(async () => {
    if (origInviteCodes === undefined) {
      delete process.env.AUTH_INVITE_CODES;
    } else {
      process.env.AUTH_INVITE_CODES = origInviteCodes;
    }
    await app?.close();
  });

  it('registers a regular web account, returns valid JWT, works for profile & password login, and blocks role escalation', async () => {
    const res = await request(app.getHttpServer())
      .post('/api/auth/register')
      .send({
        username: 'xiaoming_01',
        password: 'Password123',
        nickname: '小明同学',
        isAdmin: true,
        roles: ['admin'],
      })
      .expect(201);

    expect(res.body.token).toEqual(expect.any(String));
    expect(res.body.token.split('.')).toHaveLength(3);
    expect(res.body.userInfo).toMatchObject({
      id: 10,
      openid: 'web_xiaoming_01',
      username: 'xiaoming_01',
      nickname: '小明同学',
      roles: [],
    });
    expect(res.body.userInfo).not.toHaveProperty('password');

    const payload = tokenService.verify(res.body.token);
    expect(payload).toMatchObject({
      userId: 10,
      openid: 'web_xiaoming_01',
      roles: [],
      permissions: [],
    });

    // Token can fetch profile
    const profile = await request(app.getHttpServer())
      .get('/api/user/profile')
      .auth(res.body.token, { type: 'bearer' })
      .expect(200);
    expect(profile.body).toMatchObject({ id: 10, username: 'xiaoming_01', nickname: '小明同学' });

    // Registered user can log in via /api/auth/admin-login
    const login = await request(app.getHttpServer())
      .post('/api/auth/admin-login')
      .send({ username: 'xiaoming_01', password: 'Password123' })
      .expect(201);
    expect(login.body.token).toEqual(expect.any(String));
    expect(login.body.userInfo.username).toBe('xiaoming_01');

    // Wrong password rejected
    await request(app.getHttpServer())
      .post('/api/auth/admin-login')
      .send({ username: 'xiaoming_01', password: 'WrongPassword' })
      .expect(401);
  });

  it('rejects duplicate usernames and invalid input', async () => {
    await request(app.getHttpServer())
      .post('/api/auth/register')
      .send({ username: 'dup_user', password: 'Password123' })
      .expect(201);

    await request(app.getHttpServer())
      .post('/api/auth/register')
      .send({ username: 'dup_user', password: 'Password456' })
      .expect(400);

    await request(app.getHttpServer())
      .post('/api/auth/register')
      .send({ username: 'a', password: 'Password123' })
      .expect(400);

    await request(app.getHttpServer())
      .post('/api/auth/register')
      .send({ username: 'bad user!', password: 'Password123' })
      .expect(400);

    await request(app.getHttpServer())
      .post('/api/auth/register')
      .send({ username: 'good_user', password: '123' })
      .expect(400);

    await request(app.getHttpServer())
      .post('/api/auth/register')
      .send({ username: 'good_user', password: '      ' })
      .expect(400);
  });

  it('enforces AUTH_INVITE_CODES when configured', async () => {
    process.env.AUTH_INVITE_CODES = 'K12VIP,BETA2026';

    await request(app.getHttpServer())
      .post('/api/auth/register')
      .send({ username: 'invited_kid', password: 'Password123' })
      .expect(403);

    await request(app.getHttpServer())
      .post('/api/auth/register')
      .send({ username: 'invited_kid', password: 'Password123', inviteCode: 'WRONG' })
      .expect(403);

    const ok = await request(app.getHttpServer())
      .post('/api/auth/register')
      .send({ username: 'invited_kid', password: 'Password123', inviteCode: 'BETA2026' })
      .expect(201);
    expect(ok.body.userInfo.username).toBe('invited_kid');
  });
});
